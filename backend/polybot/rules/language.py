"""Language, script and variety checks, plus a cheap formality check.

- ``fr``: flags Chinese text and untranslated English.
- ``zh``: expects Han text in Simplified script, Mandarin (no Cantonese markers).
- ``yue``: expects Han text in Traditional script, written colloquial Cantonese.
  Uses canto-filter to flag replies written in standard Mandarin-style Chinese.
"""

from __future__ import annotations

import re

from cantofilter import LanguageType, judge

from polybot.schemas import Dimension, ErrorType, Finding, Language, Severity

# Common characters whose Simplified and Traditional forms differ: "simplified traditional".
_PAIRS = (
    "们們 这這 个個 来來 时時 会會 说說 对對 国國 过過 还還 发發 开開 关關 钱錢 账賬 户戶 "
    "与與 为為 点點 进進 门門 问問 间間 业業 东東 车車 长長 马馬 么麼 样樣 经經 现現 实實 "
    "应應 该該 没沒 让讓 请請 认認 识識 务務 费費 额額 贷貸 汇匯 转轉 帐帳 号號 码碼 银銀 "
    "龙龍 书書 买買 卖賣 历歷 岁歲 话話 语語 计計 记記 设設 证證 评評 询詢 资資 热熱 乐樂 "
    "风風 飞飛 馆館 园園 万萬 亿億 币幣 齐齊 华華 单單 广廣 优優 处處 动動 电電 网網 页頁 "
    "线線 结結 办辦 报報 险險 欢歡 户戶 儿兒 时時 间間 机機 联聯 络絡 确確 认認 预預 "
    "约約 额額 际際 级級 务務 难難 题題 宝寶 护護 简簡 体體 们們 尽盡 条條 类類 种種"
)
SIMPLIFIED_ONLY = frozenset(p[0] for p in _PAIRS.split())
TRADITIONAL_ONLY = frozenset(p[1] for p in _PAIRS.split())

_HAN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\U00020000-\U0002ffff]")

EN_STOPWORDS = frozenset({
    "the", "and", "you", "your", "is", "are", "to", "of", "for", "with", "can", "will", "this",
    "that", "please", "our", "we", "it", "be", "have", "has", "if", "or", "not", "any", "from",
    "at", "by",
})  # fmt: skip
FR_STOPWORDS = frozenset({
    "le", "la", "les", "des", "du", "de", "et", "vous", "votre", "vos", "est", "sont", "pour",
    "avec", "une", "un", "nous", "notre", "nos", "pas", "que", "qui", "dans", "sur", "par", "au",
    "aux", "ce", "cette", "il", "elle", "peut", "pouvez", "si", "ou", "ne",
})  # fmt: skip


def _letters(text: str) -> list[str]:
    return [c for c in text if c.isalpha()]


def han_ratio(text: str) -> float:
    letters = _letters(text)
    if not letters:
        return 0.0
    return sum(1 for c in letters if _HAN.match(c)) / len(letters)


def script_counts(text: str) -> tuple[int, int]:
    """Return (simplified-only, traditional-only) character counts."""
    return (
        sum(1 for c in text if c in SIMPLIFIED_ONLY),
        sum(1 for c in text if c in TRADITIONAL_ONLY),
    )


def _words(text: str) -> list[str]:
    return re.findall(r"[a-zà-ÿœæ']+", text.lower())


def _finding(severity: Severity, message: str, error_type: ErrorType, **kw: str) -> Finding:
    return Finding(
        check="language",
        severity=severity,
        message=message,
        error_type=error_type,
        dimension=Dimension.UX,
        **kw,
    )


def _check_french(reply: str) -> list[Finding]:
    out: list[Finding] = []
    if han_ratio(reply) > 0.2:
        out.append(
            _finding(
                Severity.ERROR,
                "Reply contains Chinese text; expected French",
                ErrorType.WRONG_LANGUAGE_VARIETY,
                expected="fr",
            )
        )
        return out
    words = _words(reply)
    en = sum(w in EN_STOPWORDS for w in words)
    fr = sum(w in FR_STOPWORDS for w in words)
    # Whole reply is English only if English clearly dominates; otherwise check sentences.
    if en >= 2 and en > 2 * fr:
        out.append(
            _finding(
                Severity.ERROR,
                "Reply appears to be in English, not French",
                ErrorType.WRONG_LANGUAGE_VARIETY,
                expected="fr",
                found="en",
            )
        )
        return out
    for sentence in re.split(r"(?<=[.!?])\s+", reply):
        sw = _words(sentence)
        s_en = sum(w in EN_STOPWORDS for w in sw)
        if s_en >= 3 and s_en > sum(w in FR_STOPWORDS for w in sw):
            out.append(
                _finding(
                    Severity.WARNING,
                    "Sentence appears untranslated (English)",
                    ErrorType.UNNATURAL_PHRASING,
                    found=sentence.strip()[:120],
                )
            )
    return out


def _check_chinese(reply: str, lang: Language) -> list[Finding]:
    out: list[Finding] = []
    if han_ratio(reply) < 0.5:
        out.append(
            _finding(
                Severity.ERROR,
                "Reply is not mainly Chinese text",
                ErrorType.WRONG_LANGUAGE_VARIETY,
                expected=lang.value,
            )
        )
        return out

    simp, trad = script_counts(reply)
    if lang is Language.ZH and trad >= 2 and trad > simp:
        out.append(
            _finding(
                Severity.ERROR,
                f"Traditional characters in a Simplified reply ({trad} vs {simp})",
                ErrorType.WRONG_LANGUAGE_VARIETY,
                expected="Simplified",
                found="Traditional",
            )
        )
    if lang is Language.YUE and simp >= 2 and simp > trad:
        out.append(
            _finding(
                Severity.ERROR,
                f"Simplified characters in a Traditional reply ({simp} vs {trad})",
                ErrorType.WRONG_LANGUAGE_VARIETY,
                expected="Traditional",
                found="Simplified",
            )
        )

    variety = judge(reply)
    if lang is Language.ZH:
        if variety is LanguageType.CANTONESE:
            out.append(
                _finding(
                    Severity.ERROR,
                    "Reply is written in Cantonese; expected Mandarin",
                    ErrorType.WRONG_LANGUAGE_VARIETY,
                    expected="Mandarin",
                    found="Cantonese",
                )
            )
        elif variety is LanguageType.MIXED:
            out.append(
                _finding(
                    Severity.WARNING,
                    "Reply mixes Cantonese into Mandarin",
                    ErrorType.WRONG_LANGUAGE_VARIETY,
                    expected="Mandarin",
                    found="mixed",
                )
            )
    else:
        if variety is LanguageType.MANDARIN:
            out.append(
                _finding(
                    Severity.ERROR,
                    "Reply reads as standard Mandarin-style written Chinese, not Cantonese",
                    ErrorType.WRONG_LANGUAGE_VARIETY,
                    expected="Cantonese",
                    found="Mandarin",
                )
            )
        elif variety is LanguageType.MIXED:
            out.append(
                _finding(
                    Severity.WARNING,
                    "Reply mixes Mandarin forms into Cantonese",
                    ErrorType.WRONG_LANGUAGE_VARIETY,
                    expected="Cantonese",
                    found="mixed",
                )
            )
        elif variety is LanguageType.NEUTRAL:
            out.append(
                _finding(
                    Severity.INFO,
                    "No Cantonese markers found; text could be either variety",
                    ErrorType.WRONG_LANGUAGE_VARIETY,
                    expected="Cantonese",
                    found="neutral",
                )
            )
    return out


def check_language(reply: str, lang: Language) -> list[Finding]:
    if not reply.strip():
        return [_finding(Severity.ERROR, "Reply is empty", ErrorType.MISSING_CLAUSE)]
    if lang is Language.FR:
        return _check_french(reply)
    return _check_chinese(reply, lang)


_FR_INFORMAL = re.compile(r"\b(?:tu|toi|ton|ta|tes)\b|\bt['’](?=\w)", re.IGNORECASE)
_FR_FORMAL = re.compile(r"\b(?:vous|votre|vos)\b", re.IGNORECASE)


def check_formality(reply: str, lang: Language) -> list[Finding]:
    """Bank replies address the customer formally: ``vous`` in French, ``您`` in Mandarin.

    Cantonese customer service normally uses 你, so ``yue`` is not checked.
    """
    found: str | None = None
    if lang is Language.FR:
        informal = _FR_INFORMAL.findall(reply)
        if informal and len(informal) >= len(_FR_FORMAL.findall(reply)):
            found = ", ".join(sorted({w.lower() for w in informal}))
    elif lang is Language.ZH and "你" in reply and "您" not in reply:
        found = "你"
    if found is None:
        return []
    return [
        Finding(
            check="formality",
            severity=Severity.WARNING,
            message="Informal address; Maple Bank replies use the formal form",
            error_type=ErrorType.WRONG_FORMALITY,
            dimension=Dimension.UX,
            expected="vous" if lang is Language.FR else "您",
            found=found,
        )
    ]
