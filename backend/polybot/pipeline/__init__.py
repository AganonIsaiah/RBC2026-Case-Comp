"""Run one reply through the tiers and prepare it for human sign-off.

rules (tier 1) -> Jev (tier 2) -> LLM judge, only when Jev is not confident (tier 3)
-> human review queue.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel

from polybot.cache import ResponseCache
from polybot.config import Settings, load_settings
from polybot.jev import JevScorer, make_jev
from polybot.llm import LLMJudge, make_judge
from polybot.router import JevRouter, Route, signals
from polybot.rules import run_rules
from polybot.schemas import (
    Dimension,
    ErrorType,
    EvalInput,
    Severity,
    TierResult,
    TierStatus,
)
from polybot.tiers import elapsed_ms, run_tier

Recommendation = Literal["pass", "fail", "unresolved"]
DimVerdict = Literal["pass", "fail", "unknown"]


class PipelineResult(BaseModel):
    input: EvalInput
    tiers: list[TierResult]
    route: Route
    route_reason: str
    recommendation: Recommendation
    dimensions: dict[str, DimVerdict]
    error_type: ErrorType
    llm_reason: str | None = None
    suggested_fix: str | None = None
    latency_ms: float
    cost_usd: float
    mock: bool
    # A human always decides; this is only the bot's recommendation.
    needs_human: bool = True

    def tier(self, name: str) -> TierResult | None:
        return next((t for t in self.tiers if t.tier == name), None)


@dataclass
class Pipeline:
    settings: Settings
    jev: JevScorer
    judge: LLMJudge
    router: JevRouter = field(default_factory=JevRouter)
    skip_tiers: set[str] = field(default_factory=set)

    @classmethod
    def from_settings(cls, settings: Settings | None = None) -> Pipeline:
        s = settings or load_settings()
        cache = ResponseCache(s.cache_path)
        return cls(s, make_jev(s, cache), make_judge(s, cache))

    def run_cheap_tiers(self, inp: EvalInput) -> list[TierResult]:
        t = self.settings.tier_timeout_s
        tiers = [run_tier("rules", lambda: run_rules(inp, settings=self.settings), t["rules"])]
        if "jev" not in self.skip_tiers:
            tiers.append(run_tier("jev", lambda: self.jev.score(inp), t["jev"]))
        return tiers

    def run_llm(self, inp: EvalInput) -> TierResult:
        return run_tier("llm", lambda: self.judge.judge(inp), self.settings.tier_timeout_s["llm"])

    def evaluate(self, inp: EvalInput, force_llm: bool = False) -> PipelineResult:
        t0 = time.perf_counter()
        tiers = self.run_cheap_tiers(inp)
        by = {x.tier: x for x in tiers}
        decision = self.router.decide(signals(by.get("rules"), by.get("jev")))
        llm = None
        if decision.route == "llm" or force_llm:
            llm = self.run_llm(inp)
            tiers.append(llm)
        return assemble(
            inp, tiers, decision.route, decision.reason, elapsed_ms(t0), self.settings.is_mock
        )


def _rule_dimensions(rules: TierResult | None) -> dict[str, DimVerdict]:
    dims: dict[str, DimVerdict] = {d.value: "unknown" for d in Dimension}
    if rules is None or rules.status is not TierStatus.OK:
        return dims
    for d in (Dimension.CONTENT, Dimension.UX):
        dims[d.value] = "pass"
    for f in rules.findings:
        if f.severity is Severity.ERROR and f.dimension is not None:
            dims[f.dimension.value] = "fail"
    return dims


def assemble(
    inp: EvalInput,
    tiers: list[TierResult],
    route: Route,
    reason: str,
    latency_ms: float,
    mock: bool,
) -> PipelineResult:
    by = {x.tier: x for x in tiers}
    rules, jev, llm = by.get("rules"), by.get("jev"), by.get("llm")
    dims = _rule_dimensions(rules)
    error_type = ErrorType.NONE
    llm_reason = fix = None
    if route == "llm" or llm is not None:
        if llm is not None and llm.status is TierStatus.OK:
            v = llm.data["verdict"]
            dims = {"content": v["content"], "context": v["context"], "ux": v["ux"]}
            error_type = ErrorType(v["error_type"])
            llm_reason, fix = v["reason"], v.get("suggested_fix")
            rec: Recommendation = "fail" if "fail" in dims.values() else "pass"
        else:
            rec = "unresolved"
    else:
        rec = route  # type: ignore[assignment]
        if rec == "fail":
            errs = [
                f
                for f in (rules.findings if rules else [])
                if f.severity is Severity.ERROR and f.error_type
            ]
            if errs:
                error_type = errs[0].error_type  # type: ignore[assignment]
            elif jev is not None and jev.status is TierStatus.OK:
                error_type = ErrorType(jev.data["error_type"])
        if rec == "pass":
            dims = {k: "pass" for k in dims}
    # A failed or timed-out tier never yields a confident pass.
    if rec == "pass" and any(t.status in (TierStatus.FAILED, TierStatus.TIMEOUT) for t in tiers):
        rec = "unresolved"
    return PipelineResult(
        input=inp,
        tiers=tiers,
        route=route,
        route_reason=reason,
        recommendation=rec,
        dimensions=dims,
        error_type=error_type,
        llm_reason=llm_reason,
        suggested_fix=fix,
        latency_ms=latency_ms,
        cost_usd=round(sum(t.cost_usd for t in tiers), 8),
        mock=mock,
    )
