"""Benchmark: Jev against an LLM, and the tiered pipeline against both, on the same replies.

Every tier runs once per item (responses are cached), then each system is simulated from those
per-item results, so all systems see identical inputs and their latency and cost are comparable.
The headline numbers answer one question: how much faster and cheaper is Jev than an LLM, and
what does the pipeline keep of the LLM's accuracy while calling it far less often?
"""

from __future__ import annotations

import csv
import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from polybot.bench import metrics as M
from polybot.cache import ResponseCache, content_hash
from polybot.config import JEV_PRICE_PER_MTOK, LLM_PRICES, Settings, llm_cost
from polybot.data import Item, apply_split, dataset_hash
from polybot.pipeline import Pipeline
from polybot.router import JevRouter, signals
from polybot.schemas import Severity, TierResult, TierStatus

SYSTEMS = [
    ("rules_only", "Rules only"),
    ("jev_only", "Jev only"),
    ("llm_all", "LLM on every reply"),
    ("pipeline", "Pipeline (rules → Jev → LLM on low confidence)"),
]
CHEAP = ["rules", "jev"]


@dataclass
class Record:
    item: Item
    tiers: dict[str, TierResult]

    @property
    def y(self) -> int:
        return self.item.is_error


def collect(
    items: list[Item],
    pipe: Pipeline,
    with_llm: bool,
    progress: Callable[[int, int], None] | None = None,
) -> list[Record]:
    out = []
    for i, it in enumerate(items, 1):
        inp = it.to_input()
        tiers = {t.tier: t for t in pipe.run_cheap_tiers(inp)}
        if with_llm:
            tiers["llm"] = pipe.run_llm(inp)
        out.append(Record(it, tiers))
        if progress:
            progress(i, len(items))
    return out


def estimate_live_cost(
    settings: Settings, cheap_items: list[Item], llm_items: list[Item]
) -> dict[str, float | int]:
    cache = ResponseCache(settings.cache_path)
    from polybot.jev import build_state
    from polybot.llm import PROMPT_VERSION

    jev_new = sum(
        1
        for it in cheap_items
        if cache.get("jev", content_hash(settings.jev_model, build_state(it.to_input()), "v1"))
        is None
    )
    llm_new = sum(
        1 for it in llm_items
        if cache.get("llm", content_hash(settings.llm_model, PROMPT_VERSION, it.to_input().model_dump(mode="json"), settings.llm_effort)) is None
    )  # fmt: skip
    # Rough token budgets per call; adaptive thinking can raise LLM output tokens.
    jev_cost = jev_new * 900 * JEV_PRICE_PER_MTOK / 1_000_000
    llm_cost_est = llm_new * llm_cost(settings.llm_model, 1300, 1500)
    return {
        "jev_calls": jev_new,
        "llm_calls": llm_new,
        "jev_usd": jev_cost,
        "llm_usd": llm_cost_est,
        "total_usd": jev_cost + llm_cost_est,
    }


def _rules_flag(r: Record) -> tuple[int, float]:
    t = r.tiers.get("rules")
    if t is None or t.status is not TierStatus.OK:
        return 1, 99.0  # failure is never a pass
    errs = sum(f.severity is Severity.ERROR for f in t.findings)
    warns = sum(f.severity is Severity.WARNING for f in t.findings)
    return int(errs > 0), errs + 0.3 * warns


def _jev_score(r: Record) -> float:
    t = r.tiers.get("jev")
    if t is None or t.status is not TierStatus.OK:
        return 99.0
    d = t.data
    return max(
        1 - d["p_same_meaning"],
        d["p_missing_or_added"],
        1 - d["p_consistent_context"],
        1 - d["tone_score"] / 2,
    )


def _llm_flag(r: Record) -> int:
    t = r.tiers.get("llm")
    if t is None or t.status is not TierStatus.OK:
        return 1  # unresolved goes to a human: counted as flagged
    v = t.data["verdict"]
    return int("fail" in (v["content"], v["context"], v["ux"]))


def _lat(r: Record, names: list[str]) -> float:
    return sum(r.tiers[n].latency_ms for n in names if n in r.tiers)


def _cost(r: Record, names: list[str]) -> float:
    return sum(r.tiers[n].cost_usd for n in names if n in r.tiers)


def simulate(records: list[Record], val: list[Record]) -> dict[str, dict]:
    """Per-system arrays: pred, score (or None), latency, cost, used_llm.

    The Jev-only cut-off is the best-F1 threshold on the validation split.
    """
    jev_t = M.best_f1_threshold([r.y for r in val], [_jev_score(r) for r in val]) if val else 0.5
    router = JevRouter()
    out: dict[str, dict] = {}

    def put(name: str, pred, score, lat, cost, used, extra=None) -> None:  # noqa: ANN001
        out[name] = {
            "pred": list(map(int, pred)),
            "score": score,
            "latency": lat,
            "cost": cost,
            "used_llm": used,
            **(extra or {}),
        }

    rules = [_rules_flag(r) for r in records]
    put(
        "rules_only",
        [p for p, _ in rules],
        [s for _, s in rules],
        [_lat(r, ["rules"]) for r in records],
        [_cost(r, ["rules"]) for r in records],
        [0] * len(records),
    )
    js = [_jev_score(r) for r in records]
    put(
        "jev_only",
        [int(s >= jev_t) for s in js],
        js,
        [_lat(r, ["jev"]) for r in records],
        [_cost(r, ["jev"]) for r in records],
        [0] * len(records),
        {"threshold": jev_t},
    )
    put(
        "llm_all",
        [_llm_flag(r) for r in records],
        None,
        [_lat(r, ["llm"]) for r in records],
        [_cost(r, ["llm"]) for r in records],
        [1] * len(records),
    )
    preds, lats, costs, used = [], [], [], []
    for r in records:
        d = router.decide(signals(r.tiers.get("rules"), r.tiers.get("jev")))
        if d.route == "llm":
            preds.append(_llm_flag(r))
            used.append(1)
            lats.append(_lat(r, CHEAP + ["llm"]))
            costs.append(_cost(r, CHEAP + ["llm"]))
        else:
            preds.append(int(d.route == "fail"))
            used.append(0)
            lats.append(_lat(r, CHEAP))
            costs.append(_cost(r, CHEAP))
    put("pipeline", preds, None, lats, costs, used)
    return out


def summarize(records: list[Record], sim: dict[str, dict], n_boot: int, seed: int) -> dict:
    y = [r.y for r in records]
    groups = [r.item.source_id for r in records]
    langs = [r.item.language.value for r in records]
    etypes = [r.item.error_type.value for r in records]
    result: dict = {}
    for name, s in sim.items():
        overall = M.classification(y, s["pred"])
        overall.update(M.latency_cost(s["latency"], s["cost"]))
        overall["llm_fraction"] = float(np.mean(s["used_llm"])) if s["used_llm"] else 0.0
        overall["pr_auc"] = M.pr_auc(y, s["score"]) if s["score"] is not None else None
        overall["ci95"] = M.bootstrap_ci(groups, y, s["pred"], n_boot=n_boot, seed=seed)
        if "threshold" in s:
            overall["threshold"] = s["threshold"]
        by_lang = {}
        for lang in sorted(set(langs)):
            idx = [i for i, x in enumerate(langs) if x == lang]
            m = M.classification([y[i] for i in idx], [s["pred"][i] for i in idx])
            m.update(M.latency_cost([s["latency"][i] for i in idx], [s["cost"][i] for i in idx]))
            m["ci95"] = M.bootstrap_ci(
                [groups[i] for i in idx],
                [y[i] for i in idx],
                [s["pred"][i] for i in idx],
                n_boot=n_boot,
                seed=seed,
            )
            by_lang[lang] = m
        by_type = {}
        for et in sorted(set(etypes)):
            idx = [i for i, x in enumerate(etypes) if x == et]
            preds = [s["pred"][i] for i in idx]
            # For error types this is recall; for "none" it is the false-alarm rate.
            by_type[et] = {
                "n": len(idx),
                "flag_rate": float(np.mean(preds)),
                "metric": "false_alarm_rate" if et == "none" else "recall",
            }
        result[name] = {"overall": overall, "by_language": by_lang, "by_error_type": by_type}
    return result


def _compare(fast: dict, slow: dict) -> dict[str, float | None]:
    """How much faster and cheaper ``fast`` is than ``slow``, per reply."""
    lf, ls = fast["latency_median_ms"], slow["latency_median_ms"]
    cf, cs = fast["cost_per_1000_usd"], slow["cost_per_1000_usd"]
    return {
        "speedup_median": (ls / lf) if lf and ls else None,
        "cost_reduction": (1 - cf / cs) if cs else None,
        "f1_difference": (
            None if fast["f1"] is None or slow["f1"] is None else fast["f1"] - slow["f1"]
        ),
    }


def headline(summary: dict) -> dict:
    """The comparisons the project exists to measure."""
    llm = summary["llm_all"]["overall"]
    out = {
        "jev_vs_llm": _compare(summary["jev_only"]["overall"], llm),
        "pipeline_vs_llm": _compare(summary["pipeline"]["overall"], llm),
    }
    out["pipeline_vs_llm"]["llm_calls_avoided"] = 1 - summary["pipeline"]["overall"]["llm_fraction"]
    return out


def run_benchmark(
    settings: Settings,
    items: list[Item],
    out_dir: Path,
    *,
    final: bool,
    seed: int = 13,
    n_boot: int = 1000,
    progress: Callable[[str, int, int], None] | None = None,
) -> dict:
    eval_split = "test" if final else "validation"
    pipe = Pipeline.from_settings(settings)
    t0 = time.time()

    def prog(stage: str) -> Callable[[int, int], None] | None:
        return (lambda i, n: progress(stage, i, n)) if progress else None

    val_items = apply_split(items, "validation", seed)
    val = collect(val_items, pipe, with_llm=not final, progress=prog("validation"))
    evals = (
        collect(apply_split(items, "test", seed), pipe, with_llm=True, progress=prog("test"))
        if final
        else val
    )
    sim = simulate(evals, val)
    summary = summarize(evals, sim, n_boot, seed)

    out_dir.mkdir(parents=True, exist_ok=True)
    jev_versions = sorted(
        {
            r.tiers["jev"].data.get("model")
            for r in evals
            if r.tiers.get("jev") and r.tiers["jev"].status is TierStatus.OK
        }
    )
    verified = [r for r in evals if r.item.human_verified]
    metrics = {
        "mock": settings.is_mock,
        "split": eval_split,
        "final": final,
        "n_items": len(evals),
        "n_sources": len({r.item.source_id for r in evals}),
        "n_human_verified": len(verified),
        "headline": headline(summary),
        "systems": summary,
        "systems_labels": dict(SYSTEMS),
        "runtime_s": round(time.time() - t0, 1),
    }
    if verified:
        metrics["systems_verified_only"] = summarize(
            verified, simulate(verified, val), n_boot, seed
        )
    config = {
        "created_utc": datetime.now(UTC).isoformat(),
        "mode": settings.mode,
        "seed": seed,
        "split": eval_split,
        "dataset_hash": dataset_hash(items),
        "n_items_total": len(items),
        "models": {
            "jev_requested": settings.jev_model,
            "jev_answered": jev_versions,
            "llm": settings.llm_model,
            "llm_effort": settings.llm_effort,
        },
        "prices_usd_per_mtok": {
            "jev_input": JEV_PRICE_PER_MTOK,
            "llm_input_output": list(LLM_PRICES[settings.llm_model]),
        },
        "thresholds": {
            "router": JevRouter.thresholds(),
            "jev_only": sim["jev_only"].get("threshold"),
        },
        "bootstrap": {"n": n_boot, "grouped_by": "source_id"},
    }
    (out_dir / "metrics.json").write_text(json.dumps(metrics, indent=2), "utf-8")
    (out_dir / "config.json").write_text(json.dumps(config, indent=2), "utf-8")
    with (out_dir / "predictions.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(
            ["id", "source_id", "language", "label", "error_type", "human_verified"]
            + [f"{k}_pred" for k, _ in SYSTEMS]
            + ["pipeline_used_llm", "jev_latency_ms", "llm_latency_ms", "jev_cost_usd", "llm_cost_usd"]
        )  # fmt: skip
        for i, r in enumerate(evals):
            w.writerow(
                [r.item.id, r.item.source_id, r.item.language.value, r.y, r.item.error_type.value, r.item.human_verified]
                + [sim[k]["pred"][i] for k, _ in SYSTEMS]
                + [sim["pipeline"]["used_llm"][i], _lat(r, ["jev"]), _lat(r, ["llm"]), _cost(r, ["jev"]), _cost(r, ["llm"])]
            )  # fmt: skip
    return metrics


def latest_results(results_dir: Path) -> tuple[Path, dict] | None:
    """Most recent non-mock result. Mock runs never count as results."""
    if not results_dir.exists():
        return None
    for d in sorted((p for p in results_dir.iterdir() if p.is_dir()), reverse=True):
        f = d / "metrics.json"
        if f.exists():
            m = json.loads(f.read_text("utf-8"))
            if not m.get("mock"):
                return d, m
    return None


def latest_payload(results_dir: Path) -> dict:
    """What ``GET /api/benchmark/latest`` returns: the latest real run, or an empty state."""
    found = latest_results(results_dir)
    if found is None:
        return {
            "available": False,
            "message": "Not yet measured. Run `POLYBOT_MODE=live uv run polybot bench --final`.",
        }
    path, metrics = found
    cfg = path / "config.json"
    return {
        "available": True,
        "run": path.name,
        "metrics": metrics,
        "config": json.loads(cfg.read_text("utf-8")) if cfg.exists() else None,
    }
