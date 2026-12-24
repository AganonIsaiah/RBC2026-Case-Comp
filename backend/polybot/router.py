"""Decide what happens after the cheap tiers: auto-pass, auto-fail, or escalate to the LLM.

The rule is simple and readable on purpose. Rule-check errors fail outright. Otherwise Jev's
confidence decides: clearly clean or clearly wrong replies are settled without the LLM, and
only low-confidence replies (Jev scores in the uncertain band) go to the paid LLM judge.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from polybot.schemas import Severity, TierResult, TierStatus

Route = Literal["pass", "fail", "llm"]


@dataclass(frozen=True)
class Decision:
    route: Route
    reason: str


@dataclass(frozen=True)
class Signals:
    """What the router looks at, pulled out of the tier results."""

    rules_ok: bool
    rules_errors: int
    rules_warnings: int
    jev_ok: bool
    jev_same: float = 0.5
    jev_missing: float = 0.5
    jev_consistent: float = 0.5
    jev_tone: float = 0.5  # Score question, normalised to 0-1
    jev_p_none: float = 0.5  # probability of "no error" from the Choice question


def signals(rules: TierResult | None, jev: TierResult | None) -> Signals:
    rules_ok = rules is not None and rules.status is TierStatus.OK
    errors = warnings = 0
    if rules_ok:
        errors = sum(f.severity is Severity.ERROR for f in rules.findings)
        warnings = sum(f.severity is Severity.WARNING for f in rules.findings)
    if jev is None or jev.status is not TierStatus.OK:
        return Signals(rules_ok, errors, warnings, jev_ok=False)
    d = jev.data
    return Signals(
        rules_ok,
        errors,
        warnings,
        jev_ok=True,
        jev_same=d["p_same_meaning"],
        jev_missing=d["p_missing_or_added"],
        jev_consistent=d["p_consistent_context"],
        jev_tone=d["tone_score"] / 2.0,
        jev_p_none=d.get("error_type_probs", {}).get("none", 0.0),
    )


class JevRouter:
    """Escalate to the LLM only when Jev is not confident either way."""

    # Jev Noul thresholds follow the docs' starting point: >= 0.7 means yes, <= 0.3 means no.
    CONFIDENT_YES = 0.7
    CONFIDENT_NO = 0.3
    TONE_GOOD = 0.6  # Score of 1.2 out of 2
    CHOICE_NONE = 0.67  # probability of "none" needed to trust a clean Choice answer

    def decide(self, s: Signals) -> Decision:
        if not s.rules_ok or not s.jev_ok:
            return Decision("llm", "a cheap tier failed or did not run")
        if s.rules_errors > 0:
            return Decision("fail", "rule check found an error")
        if (
            s.jev_same < self.CONFIDENT_NO
            or s.jev_missing > self.CONFIDENT_YES
            or s.jev_consistent < self.CONFIDENT_NO
        ):
            return Decision("fail", "Jev is confident there is a meaning or context error")
        if (
            s.rules_warnings == 0
            and s.jev_same >= self.CONFIDENT_YES
            and s.jev_missing <= self.CONFIDENT_NO
            and s.jev_consistent >= self.CONFIDENT_YES
            and s.jev_tone >= self.TONE_GOOD
            and s.jev_p_none >= self.CHOICE_NONE
        ):
            return Decision("pass", "Jev is confident the reply is clean")
        return Decision("llm", "Jev confidence is low")

    @classmethod
    def thresholds(cls) -> dict[str, float]:
        return {
            k: getattr(cls, k)
            for k in ("CONFIDENT_YES", "CONFIDENT_NO", "TONE_GOOD", "CHOICE_NONE")
        }
