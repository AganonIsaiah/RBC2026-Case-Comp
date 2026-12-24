"""Signals used by mock components so demo output is plausible.

Mock Jev and LLM have no access to labels. They look at the cheap rule findings,
plus deterministic noise. Their output is *demo data*: never use it for benchmark metrics.
"""

from __future__ import annotations

from dataclasses import dataclass

from polybot.config import Settings
from polybot.rules import run_rules
from polybot.schemas import Dimension, ErrorType, EvalInput, Severity


@dataclass(frozen=True)
class RuleSignals:
    content_errors: int
    content_warnings: int
    ux_errors: int
    ux_warnings: int
    top_error_type: ErrorType


def rule_signals(inp: EvalInput) -> RuleSignals:
    r = run_rules(inp, settings=Settings(mode="mock", spellcheck="off"), spellers={})
    counts = {(d, s): 0 for d in Dimension for s in Severity}
    types: dict[ErrorType, int] = {}
    for f in r.findings:
        if f.dimension is None:
            continue
        counts[(f.dimension, f.severity)] += 1
        if f.error_type and f.severity is not Severity.INFO:
            types[f.error_type] = types.get(f.error_type, 0) + (
                2 if f.severity is Severity.ERROR else 1
            )
    top = max(types, key=lambda t: types[t]) if types else ErrorType.NONE
    return RuleSignals(
        content_errors=counts[(Dimension.CONTENT, Severity.ERROR)],
        content_warnings=counts[(Dimension.CONTENT, Severity.WARNING)],
        ux_errors=counts[(Dimension.UX, Severity.ERROR)],
        ux_warnings=counts[(Dimension.UX, Severity.WARNING)],
        top_error_type=top,
    )
