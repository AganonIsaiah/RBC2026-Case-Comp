"""Shared data types for every tier of the pipeline."""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field


class Language(StrEnum):
    FR = "fr"  # French (Canada)
    ZH = "zh"  # Mandarin, Simplified script
    YUE = "yue"  # Cantonese, Traditional script, written colloquial

    @property
    def html_lang(self) -> str:
        return {"fr": "fr", "zh": "zh-Hans", "yue": "yue-Hant"}[self.value]


class Dimension(StrEnum):
    CONTENT = "content"
    CONTEXT = "context"
    UX = "ux"


class ErrorType(StrEnum):
    # content
    WRONG_NUMBER = "wrong_number"
    WRONG_CURRENCY = "wrong_currency"
    DROPPED_NEGATION = "dropped_negation"
    MISSING_CLAUSE = "missing_clause"
    ADDED_CLAIM = "added_claim"
    WRONG_TERM = "wrong_term"
    # context
    IGNORES_EARLIER_TURN = "ignores_earlier_turn"
    CONTRADICTS_EARLIER_TURN = "contradicts_earlier_turn"
    # ux
    WRONG_FORMALITY = "wrong_formality"
    UNNATURAL_PHRASING = "unnatural_phrasing"
    WRONG_LANGUAGE_VARIETY = "wrong_language_variety"
    NONE = "none"

    @property
    def dimension(self) -> Dimension | None:
        return ERROR_DIMENSION.get(self)


ERROR_DIMENSION: dict[ErrorType, Dimension] = {
    **{
        e: Dimension.CONTENT
        for e in (
            ErrorType.WRONG_NUMBER,
            ErrorType.WRONG_CURRENCY,
            ErrorType.DROPPED_NEGATION,
            ErrorType.MISSING_CLAUSE,
            ErrorType.ADDED_CLAIM,
            ErrorType.WRONG_TERM,
        )
    },
    ErrorType.IGNORES_EARLIER_TURN: Dimension.CONTEXT,
    ErrorType.CONTRADICTS_EARLIER_TURN: Dimension.CONTEXT,
    ErrorType.WRONG_FORMALITY: Dimension.UX,
    ErrorType.UNNATURAL_PHRASING: Dimension.UX,
    ErrorType.WRONG_LANGUAGE_VARIETY: Dimension.UX,
}


class Turn(BaseModel):
    role: Literal["user", "assistant"]
    text: str


class EvalInput(BaseModel):
    language: Language
    conversation: list[Turn] = Field(
        default_factory=list, description="Earlier turns, oldest first"
    )
    approved_answer_en: str
    reply: str


class Severity(StrEnum):
    INFO = "info"  # worth showing, should not on its own fail a reply
    WARNING = "warning"  # likely problem
    ERROR = "error"  # strong evidence of a defect


class Finding(BaseModel):
    check: str  # e.g. numbers, glossary, language, formality, spelling
    severity: Severity
    message: str
    error_type: ErrorType | None = None
    dimension: Dimension | None = None
    expected: str | None = None
    found: str | None = None
    span: tuple[int, int] | None = Field(
        default=None, description="Character offsets in the NFKC-normalised reply"
    )


class TierStatus(StrEnum):
    OK = "ok"
    SKIPPED = "skipped"
    FAILED = "failed"
    TIMEOUT = "timeout"


class TierResult(BaseModel):
    tier: str
    status: TierStatus
    latency_ms: float
    cost_usd: float = 0.0
    findings: list[Finding] = Field(default_factory=list)
    data: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None

    @property
    def has_errors(self) -> bool:
        return any(f.severity is Severity.ERROR for f in self.findings)
