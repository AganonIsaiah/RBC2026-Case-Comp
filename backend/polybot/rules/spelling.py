"""Spelling / wrong-character checkers behind one interface.

Backends (installed with ``uv sync --extra spell``):

- ``fr``: LanguageTool (fr-CA) via language-tool-python. Needs Java 17+; downloads ~260 MB
  the first time it runs.
- ``zh``: pycorrector's MacBERT corrector. Imports torch; downloads ~400 MB the first time.
- ``yue``: no backend. pycorrector targets Mandarin and would "correct" Cantonese characters.
"""

from __future__ import annotations

import importlib.util
from typing import Protocol

from polybot.config import Settings
from polybot.schemas import Dimension, ErrorType, Finding, Language, Severity


class Speller(Protocol):
    name: str

    def check(self, text: str) -> list[Finding]: ...


def _spelling_finding(message: str, found: str, expected: str, span: tuple[int, int]) -> Finding:
    return Finding(
        check="spelling",
        severity=Severity.WARNING,
        message=message,
        error_type=ErrorType.UNNATURAL_PHRASING,
        dimension=Dimension.UX,
        found=found,
        expected=expected or None,
        span=span,
    )


class LanguageToolSpeller:
    name = "languagetool-fr-CA"
    # Typography rules (spacing around punctuation) are noise for this purpose.
    IGNORED_CATEGORIES = frozenset({"TYPOGRAPHY", "CASING"})

    def __init__(self) -> None:
        self._tool = None

    def _get(self):  # noqa: ANN202
        if self._tool is None:
            import language_tool_python

            self._tool = language_tool_python.LanguageTool("fr-CA")
        return self._tool

    def check(self, text: str) -> list[Finding]:
        out = []
        for m in self._get().check(text):
            if m.category in self.IGNORED_CATEGORIES:
                continue
            start, end = m.offset, m.offset + m.error_length
            out.append(
                _spelling_finding(
                    f"{m.message} [{m.rule_id}]",
                    text[start:end],
                    " / ".join(m.replacements[:3]),
                    (start, end),
                )
            )
        return out


class PycorrectorSpeller:
    name = "pycorrector-macbert"
    # Corrections between variant forms that are both valid Simplified Chinese.
    IGNORED_CORRECTIONS = frozenset({("余", "馀")})

    def __init__(self) -> None:
        self._model = None

    def _get(self):  # noqa: ANN202
        if self._model is None:
            from pycorrector import MacBertCorrector

            self._model = MacBertCorrector()
        return self._model

    def check(self, text: str) -> list[Finding]:
        result = self._get().correct(text)
        return [
            _spelling_finding("Possible wrong character", wrong, right, (pos, pos + len(wrong)))
            for wrong, right, pos in result.get("errors", [])
            if (wrong, right) not in self.IGNORED_CORRECTIONS
        ]


def _available(module: str) -> bool:
    return importlib.util.find_spec(module) is not None


_CACHE: dict[Language, Speller] = {}


def get_spellers(settings: Settings) -> tuple[dict[Language, Speller], str | None]:
    """Return available spellers and, if any are off, the reason.

    ``auto`` enables them only in live mode, so mock mode never downloads models.
    ``on`` raises if a backend is missing, rather than silently skipping it.
    """
    if settings.spellcheck == "off":
        return {}, "disabled (POLYBOT_SPELLCHECK=off)"
    if settings.spellcheck == "auto" and settings.mode == "mock":
        return {}, "skipped in mock mode (set POLYBOT_SPELLCHECK=on to run)"

    wanted = {
        Language.FR: ("language_tool_python", LanguageToolSpeller),
        Language.ZH: ("pycorrector", PycorrectorSpeller),
    }
    spellers: dict[Language, Speller] = {}
    missing = []
    for lang, (module, cls) in wanted.items():
        if not _available(module):
            missing.append(module)
            continue
        spellers[lang] = _CACHE.setdefault(lang, cls())
    if missing and settings.spellcheck == "on":
        raise RuntimeError(
            f"POLYBOT_SPELLCHECK=on but {', '.join(missing)} not installed; "
            "run `uv sync --extra spell`"
        )
    reason = f"not installed: {', '.join(missing)}" if missing else None
    return spellers, reason
