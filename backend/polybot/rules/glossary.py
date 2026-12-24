"""Required-terminology check against ``data/glossary.json``."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from polybot.schemas import Dimension, ErrorType, Finding, Language, Severity


@dataclass(frozen=True)
class Term:
    id: str
    en: tuple[str, ...]
    targets: dict[str, tuple[str, ...]]
    avoid: dict[str, tuple[str, ...]] = field(default_factory=dict)


@dataclass(frozen=True)
class Glossary:
    terms: tuple[Term, ...]

    @classmethod
    def from_dict(cls, raw: dict) -> Glossary:
        terms = []
        for t in raw["terms"]:
            terms.append(
                Term(
                    id=t["id"],
                    en=tuple(t["en"]),
                    targets={lang.value: tuple(t.get(lang.value, [])) for lang in Language},
                    avoid={k: tuple(v) for k, v in t.get("avoid", {}).items()},
                )
            )
        return cls(tuple(terms))


@lru_cache(maxsize=8)
def load_glossary(path: Path) -> Glossary:
    return Glossary.from_dict(json.loads(path.read_text(encoding="utf-8")))


def _en_pattern(term: str) -> re.Pattern[str]:
    # Acronyms (PIN) are case-sensitive so "pin" in "spin" or "pin it" is not matched.
    flags = 0 if term.isupper() else re.IGNORECASE
    return re.compile(rf"(?<![\w-]){re.escape(term)}(?![\w-])", flags)


def _contains(text: str, term: str, lang: Language, whole_word: bool = False) -> bool:
    if lang is Language.FR:
        # Left boundary only by default, so "frauduleu" matches frauduleux/frauduleuse.
        flags = 0 if term.isupper() else re.IGNORECASE
        end = r"(?![\w-])" if whole_word else ""
        pattern = rf"(?<![\w-]){re.escape(term)}{end}"
        return re.search(pattern, text.replace("’", "'"), flags) is not None
    return term.casefold() in text.casefold()


def check_glossary(
    approved_en: str, reply: str, lang: Language, glossary: Glossary
) -> list[Finding]:
    findings: list[Finding] = []
    for term in glossary.terms:
        targets = term.targets.get(lang.value, ())
        required = targets and any(_en_pattern(e).search(approved_en) for e in term.en)
        if required and not any(_contains(reply, t, lang) for t in targets):
            findings.append(
                Finding(
                    check="glossary",
                    severity=Severity.WARNING,
                    error_type=ErrorType.WRONG_TERM,
                    dimension=Dimension.CONTENT,
                    message=f"Required term for '{term.en[0]}' not found",
                    expected=" / ".join(targets),
                )
            )
        for bad in term.avoid.get(lang.value, ()):
            if _contains(reply, bad, lang, whole_word=True) and not any(
                _contains(reply, t, lang) and bad.casefold() in t.casefold() for t in targets
            ):
                findings.append(
                    Finding(
                        check="glossary",
                        severity=Severity.WARNING,
                        error_type=ErrorType.WRONG_TERM,
                        dimension=Dimension.CONTENT,
                        message=f"Avoided term used for '{term.en[0]}'",
                        expected=" / ".join(targets),
                        found=bad,
                    )
                )
    return findings
