"""Tier 1: cheap deterministic checks that return structured findings."""

from __future__ import annotations

import time
from collections import Counter
from collections.abc import Callable, Mapping

from polybot.config import Settings, load_settings
from polybot.rules.glossary import Glossary, check_glossary, load_glossary
from polybot.rules.language import check_formality, check_language
from polybot.rules.numbers import DiffKind, Mention, NumberDiff, compare, extract
from polybot.rules.spelling import Speller, get_spellers
from polybot.schemas import (
    Dimension,
    ErrorType,
    EvalInput,
    Finding,
    Language,
    Severity,
    TierResult,
    TierStatus,
)

__all__ = ["run_rules", "number_findings"]


def _diff_to_finding(d: NumberDiff) -> Finding:
    a, r = d.approved, d.reply
    expected = a.display() if a else None
    found = r.display() if r else None
    span = r.span if r else None
    sev = Severity.INFO if d.trivial else Severity.ERROR
    match d.kind:
        case DiffKind.WRONG_VALUE:
            msg, et = f"Expected {a.kind} {expected}, found {found}", ErrorType.WRONG_NUMBER  # type: ignore[union-attr]
        case DiffKind.WRONG_CURRENCY:
            msg, et = f"Currency differs: {expected} vs {found}", ErrorType.WRONG_CURRENCY
        case DiffKind.MISSING:
            msg, et = (
                f"{a.kind.capitalize()} {expected} missing from reply",
                ErrorType.MISSING_CLAUSE,
            )  # type: ignore[union-attr]
        case DiffKind.UNEXPECTED:
            msg, et = f"{r.kind.capitalize()} {found} not in approved answer", ErrorType.ADDED_CLAIM  # type: ignore[union-attr]
        case DiffKind.LOOSE_MATCH:
            msg, et = f"Same value, different form: {d.note}", ErrorType.WRONG_NUMBER
            sev = Severity.WARNING if "currency" in d.note or "percent" in d.note else Severity.INFO
    return Finding(
        check="numbers",
        severity=sev,
        message=msg,
        error_type=et,
        dimension=Dimension.CONTENT,
        expected=expected,
        found=found,
        span=span,
    )


def number_findings(
    approved_en: str, reply: str, lang: Language
) -> tuple[list[Finding], list[Mention], list[Mention]]:
    a = extract(approved_en, "en")
    r = extract(reply, lang.value)
    return [_diff_to_finding(d) for d in compare(a, r)], a, r


def _mention_dict(m: Mention) -> dict[str, object]:
    return {"kind": m.kind.value, "value": m.value, "currency": m.currency, "raw": m.raw}


def run_rules(
    inp: EvalInput,
    *,
    settings: Settings | None = None,
    glossary: Glossary | None = None,
    spellers: Mapping[Language, Speller] | None = None,
) -> TierResult:
    """Run every tier-1 check. A crashing check is recorded and marks the tier as failed;
    it is never treated as a pass."""
    t0 = time.perf_counter()
    settings = settings or load_settings()
    findings: list[Finding] = []
    checks: dict[str, str] = {}
    data: dict[str, object] = {}
    errors: list[str] = []

    def run(name: str, fn: Callable[[], list[Finding]]) -> None:
        try:
            findings.extend(fn())
            checks[name] = "ok"
        except Exception as e:  # noqa: BLE001 - every failure is recorded, then routed to a human
            checks[name] = "failed"
            errors.append(f"{name}: {type(e).__name__}: {e}")
            findings.append(
                Finding(check=name, severity=Severity.ERROR, message=f"Check failed: {e}")
            )

    def numbers() -> list[Finding]:
        f, a, r = number_findings(inp.approved_answer_en, inp.reply, inp.language)
        data["approved_numbers"] = [_mention_dict(m) for m in a]
        data["reply_numbers"] = [_mention_dict(m) for m in r]
        return f

    def glossary_check() -> list[Finding]:
        g = glossary or load_glossary(settings.data_dir / "glossary.json")
        return check_glossary(inp.approved_answer_en, inp.reply, inp.language, g)

    run("numbers", numbers)
    run("glossary", glossary_check)
    run("language", lambda: check_language(inp.reply, inp.language))
    run("formality", lambda: check_formality(inp.reply, inp.language))

    skip_reason: str | None = None
    if spellers is None:
        try:
            spellers, skip_reason = get_spellers(settings)
        except Exception as e:  # noqa: BLE001
            spellers = {}
            setup_error = e

            def fail() -> list[Finding]:
                raise setup_error

            run("spelling", fail)
    if "spelling" not in checks:
        speller = spellers.get(inp.language)
        if speller is not None:
            run("spelling", lambda: speller.check(inp.reply))
            data["speller"] = speller.name
        else:
            checks["spelling"] = "skipped"
            data["spelling_skipped"] = skip_reason or f"no spell checker for {inp.language}"

    counts = Counter(f.severity.value for f in findings)
    data["checks"] = checks
    data["counts"] = {s.value: counts.get(s.value, 0) for s in Severity}
    data["counts_by_check"] = dict(
        Counter(f.check for f in findings if f.severity is not Severity.INFO)
    )
    return TierResult(
        tier="rules",
        status=TierStatus.FAILED if errors else TierStatus.OK,
        latency_ms=round((time.perf_counter() - t0) * 1000, 3),
        cost_usd=0.0,
        findings=findings,
        data=data,
        error="; ".join(errors) or None,
    )
