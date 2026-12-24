"""Helpers shared by tiers: timing, timeouts, failure capture and mock noise."""

from __future__ import annotations

import concurrent.futures as cf
import hashlib
import math
import time
from collections.abc import Callable

from polybot.schemas import TierResult, TierStatus

_POOL = cf.ThreadPoolExecutor(max_workers=16, thread_name_prefix="polybot-tier")


def run_tier(name: str, fn: Callable[[], TierResult], timeout_s: float) -> TierResult:
    """Run ``fn`` with a timeout. Failures and timeouts become results, never passes."""
    t0 = time.perf_counter()
    future = _POOL.submit(fn)
    try:
        return future.result(timeout=timeout_s)
    except cf.TimeoutError:
        return TierResult(
            tier=name,
            status=TierStatus.TIMEOUT,
            latency_ms=round((time.perf_counter() - t0) * 1000, 3),
            error=f"timed out after {timeout_s:g}s",
        )
    except Exception as e:  # noqa: BLE001 - recorded and routed to a human
        return TierResult(
            tier=name,
            status=TierStatus.FAILED,
            latency_ms=round((time.perf_counter() - t0) * 1000, 3),
            error=f"{type(e).__name__}: {e}",
        )


def noise(*parts: str) -> float:
    """Deterministic pseudo-random value in [-0.5, 0.5) for mock components."""
    h = hashlib.sha256("|".join(parts).encode("utf-8")).digest()
    return int.from_bytes(h[:8], "big") / 2**64 - 0.5


def sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x))


def elapsed_ms(t0: float) -> float:
    return round((time.perf_counter() - t0) * 1000, 3)
