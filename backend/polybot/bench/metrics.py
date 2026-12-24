"""Classification, cost and latency metrics with grouped bootstrap CIs."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np


def confusion(y: Sequence[int], pred: Sequence[int]) -> dict[str, int]:
    y_a, p_a = np.asarray(y, dtype=int), np.asarray(pred, dtype=int)
    return {
        "tp": int(((y_a == 1) & (p_a == 1)).sum()),
        "fp": int(((y_a == 0) & (p_a == 1)).sum()),
        "tn": int(((y_a == 0) & (p_a == 0)).sum()),
        "fn": int(((y_a == 1) & (p_a == 0)).sum()),
    }


def _safe(n: float, d: float) -> float | None:
    return None if d == 0 else n / d


def classification(y: Sequence[int], pred: Sequence[int]) -> dict[str, float | int | None]:
    c = confusion(y, pred)
    p = _safe(c["tp"], c["tp"] + c["fp"])
    r = _safe(c["tp"], c["tp"] + c["fn"])
    f1 = None if p is None or r is None or (p + r) == 0 else 2 * p * r / (p + r)
    return {
        **c,
        "n": len(y),
        "precision": p,
        "recall": r,
        "f1": f1,
        "false_alarm_rate": _safe(c["fp"], c["fp"] + c["tn"]),
    }


def pr_auc(y: Sequence[int], score: Sequence[float]) -> float | None:
    """Average precision: area under the precision-recall curve, ranking by ``score``."""
    y_a = np.asarray(y, dtype=int)
    if len(set(y_a.tolist())) < 2:
        return None
    order = np.argsort(-np.asarray(score, dtype=float), kind="stable")
    hits = y_a[order]
    precision_at_k = np.cumsum(hits) / np.arange(1, len(hits) + 1)
    return float((precision_at_k * hits).sum() / hits.sum())


def latency_cost(latency_ms: Sequence[float], cost_usd: Sequence[float]) -> dict[str, float | None]:
    lat = np.asarray(latency_ms, dtype=float)
    cost = np.asarray(cost_usd, dtype=float)
    if not len(lat):
        return {"latency_median_ms": None, "latency_p95_ms": None, "cost_per_1000_usd": None}
    return {
        "latency_median_ms": float(np.median(lat)),
        "latency_p95_ms": float(np.percentile(lat, 95)),
        "cost_per_1000_usd": float(cost.mean() * 1000),
    }


def bootstrap_ci(
    groups: Sequence[str],
    y: Sequence[int],
    pred: Sequence[int],
    n_boot: int = 1000,
    seed: int = 13,
    alpha: float = 0.05,
) -> dict[str, list[float | None]]:
    """95% CIs for precision/recall/F1/false-alarm rate, resampling whole source_ids."""
    g = np.asarray(groups)
    y_a, p_a = np.asarray(y, dtype=int), np.asarray(pred, dtype=int)
    uniq = np.unique(g)
    index = {u: np.flatnonzero(g == u) for u in uniq}
    rng = np.random.default_rng(seed)
    keys = ["precision", "recall", "f1", "false_alarm_rate"]
    samples: dict[str, list[float]] = {k: [] for k in keys}
    for _ in range(n_boot):
        pick = rng.choice(uniq, size=len(uniq), replace=True)
        idx = np.concatenate([index[u] for u in pick])
        m = classification(y_a[idx], p_a[idx])
        for k in keys:
            if m[k] is not None:
                samples[k].append(float(m[k]))  # type: ignore[arg-type]
    out: dict[str, list[float | None]] = {}
    for k in keys:
        s = samples[k]
        out[k] = (
            [float(np.quantile(s, alpha / 2)), float(np.quantile(s, 1 - alpha / 2))]
            if s
            else [None, None]
        )
    return out


def best_f1_threshold(y: Sequence[int], score: Sequence[float]) -> float:
    """Threshold on ``score`` (flag if score >= t) that maximises F1. Use on validation only."""
    s = np.asarray(score, dtype=float)
    best_t, best_f = float(np.max(s)) + 1e-9, -1.0
    for t in np.unique(s):
        f = classification(y, (s >= t).astype(int))["f1"] or 0.0
        if f > best_f:
            best_t, best_f = float(t), f
    return best_t
