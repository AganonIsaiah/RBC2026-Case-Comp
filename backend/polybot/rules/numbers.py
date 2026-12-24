"""Extract numeric facts from text and compare them across languages.

Facts are phone numbers, dates, times, percentages, money amounts and plain numbers.
Extractors run in that order; each match is masked so later extractors cannot reuse it
(the year in a date is never also counted as a plain number).

Supported source languages: ``en`` (approved answers), ``fr``, ``zh``, ``yue``.
Spans refer to the NFKC-normalised text.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum

from polybot.rules.cn_numerals import CN_DIGIT_CHARS, CN_NUMERAL_CHARS, parse_cn_number

MASK = "\x00"


class Kind(StrEnum):
    NUMBER = "number"
    PERCENT = "percent"
    MONEY = "money"
    DATE = "date"
    TIME = "time"
    PHONE = "phone"


@dataclass(frozen=True)
class Mention:
    kind: Kind
    value: str  # canonical: decimal string, "YYYY-MM-DD" ("????" if no year), "HH:MM", digits
    raw: str
    span: tuple[int, int]
    currency: str | None = None
    # Other readings of the same text, e.g. "8 p.m." can also be read as the number 8 or 20.
    alts: frozenset[str] = field(default_factory=frozenset)

    @property
    def key(self) -> tuple[str, str, str | None]:
        return (self.kind, self.value, self.currency)

    def display(self) -> str:
        if self.kind is Kind.MONEY:
            return f"{self.value} {self.currency}"
        if self.kind is Kind.PERCENT:
            return f"{self.value}%"
        return self.value


def canon(d: Decimal) -> str:
    s = format(d.normalize(), "f")
    return s.rstrip("0").rstrip(".") if "." in s else s


# --------------------------------------------------------------------------- patterns

NUM_EN = r"(?<![\d.,])(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?!\d)"
# French: space (incl. no-break spaces, normalised by NFKC) for thousands, comma for decimals.
NUM_FR = r"(?<![\d,])(?:\d{1,3}(?: \d{3})+(?!\d)|\d+)(?:,\d+)?(?!\d)"
ARABIC_ZH = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
ZH_RUN = (
    rf"(?:{ARABIC_ZH}|[{CN_NUMERAL_CHARS}])"
    rf"(?:{ARABIC_ZH}|[{CN_NUMERAL_CHARS}]|[点點](?=[\d{CN_DIGIT_CHARS}]))*"
)

MULTIPLIERS = {
    "k": 1000, "thousand": 1000, "mille": 1000,
    "m": 10**6, "million": 10**6, "millions": 10**6,
    "billion": 10**9, "milliard": 10**9, "milliards": 10**9,
}  # fmt: skip


def _num_en(s: str) -> Decimal:
    return Decimal(s.replace(",", ""))


def _num_fr(s: str) -> Decimal:
    return Decimal(s.replace(" ", "").replace(",", "."))


def _apply_mult(value: Decimal, mult: str | None) -> Decimal:
    if not mult:
        return value
    return value * MULTIPLIERS[mult.strip().lower()]


# Currency aliases -> code. "DOLLAR" is an unqualified dollar, treated as compatible with CAD
# because Maple Bank is Canadian.
CURRENCY_CODES: dict[str, str] = {
    "$": "DOLLAR", "dollar": "DOLLAR", "dollars": "DOLLAR",
    "c$": "CAD", "ca$": "CAD", "cad": "CAD", "$ ca": "CAD", "$ can": "CAD",
    "canadian dollars": "CAD", "dollars canadiens": "CAD", "dollar canadien": "CAD",
    "us$": "USD", "usd": "USD", "$ us": "USD", "us dollars": "USD",
    "dollars américains": "USD", "dollar américain": "USD", "dollars us": "USD",
    "€": "EUR", "eur": "EUR", "euro": "EUR", "euros": "EUR",
    "£": "GBP", "hk$": "HKD",
    # Chinese
    "元": "DOLLAR", "块": "DOLLAR", "塊": "DOLLAR", "蚊": "DOLLAR", "圓": "DOLLAR",
    "加元": "CAD", "加币": "CAD", "加幣": "CAD", "加拿大元": "CAD",
    "美元": "USD", "美金": "USD",
    "港元": "HKD", "港币": "HKD", "港幣": "HKD",
    "人民币": "CNY", "人民幣": "CNY",
    "欧元": "EUR", "歐元": "EUR", "英镑": "GBP", "英鎊": "GBP",
}  # fmt: skip


def currency_code(alias: str) -> str:
    key = re.sub(r"\s+", " ", alias.strip().lower())
    if key in CURRENCY_CODES:
        return CURRENCY_CODES[key]
    # Spelling variants such as "dollar US" or "dollars canadien".
    if "us" in key or "améric" in key:
        return "USD"
    if "ca" in key:
        return "CAD"
    if "euro" in key:
        return "EUR"
    if "$" in key or "dollar" in key:
        return "DOLLAR"
    raise KeyError(f"unknown currency {alias!r}")


def currencies_compatible(a: str | None, b: str | None) -> bool:
    return a == b or {a, b} == {"DOLLAR", "CAD"}


EN_MONTHS = {
    m: i + 1
    for i, names in enumerate(
        [
            ("January", "Jan"),
            ("February", "Feb"),
            ("March", "Mar"),
            ("April", "Apr"),
            ("May",),
            ("June", "Jun"),
            ("July", "Jul"),
            ("August", "Aug"),
            ("September", "Sep", "Sept"),
            ("October", "Oct"),
            ("November", "Nov"),
            ("December", "Dec"),
        ]  # fmt: skip
    )
    for m in names
}
FR_MONTHS = {
    "janvier": 1, "février": 2, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6,
    "juillet": 7, "août": 8, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11,
    "décembre": 12, "decembre": 12,
}  # fmt: skip
_EN_MONTH_RE = "|".join(sorted(EN_MONTHS, key=len, reverse=True))
_FR_MONTH_RE = "|".join(sorted(FR_MONTHS, key=len, reverse=True))

EN_WORDS = {
    "zero": 0, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20,
    "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "ninety": 90,
}  # fmt: skip
# "un/une" and "one" are skipped: as articles they are far more common than as numbers.
FR_WORDS = {
    "zéro": 0, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7, "huit": 8,
    "neuf": 9, "dix": 10, "onze": 11, "douze": 12, "quinze": 15, "vingt": 20, "trente": 30,
    "quarante": 40, "cinquante": 50, "soixante": 60, "quatre-vingt-dix": 90,
}  # fmt: skip

ZH_PERIODS_PM = {"下午", "晚上", "傍晚", "下晝", "晏晝", "夜晚", "晚黑", "夜晚黑", "中午"}
ZH_PERIODS = sorted(
    ZH_PERIODS_PM | {"上午", "早上", "凌晨", "朝早", "朝頭早", "半夜", "早晨"},
    key=len,
    reverse=True,
)
# Classifiers / units that make a bare Chinese numeral a quantity rather than part of a word
# (so 一下, 统一, 千万不要, 十分 are not read as numbers).
ZH_CLASSIFIER = (
    r"(?=\s*(?:[个個天日号號年周週星礼禮次张張笔筆位份倍岁歲间間家项項种種条條粒成部台步元块塊蚊工营營]"
    r"|小[时時]|分[钟鐘]|[钟鐘]頭|[钟鐘]头|秒))"
)


# --------------------------------------------------------------------------- extraction


@dataclass
class _Scanner:
    text: str
    masked: list[str] = field(init=False)
    found: list[Mention] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.masked = list(self.text)

    @property
    def current(self) -> str:
        return "".join(self.masked)

    def scan(
        self,
        pattern: str | re.Pattern[str],
        build: Callable[[re.Match[str]], Mention | None],
        flags: int = 0,
    ) -> None:
        rx = pattern if isinstance(pattern, re.Pattern) else re.compile(pattern, flags)
        for m in list(rx.finditer(self.current)):
            mention = build(m)
            if mention is None:
                continue
            self.found.append(mention)
            for i in range(m.start(), m.end()):
                self.masked[i] = MASK

    def raw(self, m: re.Match[str]) -> str:
        return self.text[m.start() : m.end()]


def _cn_or_int(s: str) -> int:
    return int(parse_cn_number(s))


def _date(m: re.Match[str], raw: str, year: str | None, month: int, day: int) -> Mention | None:
    if not (1 <= month <= 12 and 1 <= day <= 31):
        return None
    y = year if year else "????"
    return Mention(Kind.DATE, f"{y}-{month:02d}-{day:02d}", raw, m.span())


def _time(m: re.Match[str], raw: str, hour: int, minute: int, *written: int) -> Mention | None:
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    alts = frozenset(str(w) for w in {hour, *written}) if minute == 0 else frozenset()
    return Mention(Kind.TIME, f"{hour:02d}:{minute:02d}", raw, m.span(), alts=alts)


def _extract_phones(sc: _Scanner) -> None:
    def build(m: re.Match[str]) -> Mention:
        digits = re.sub(r"\D", "", m.group(0))
        if len(digits) == 11 and digits.startswith("1"):
            digits = digits[1:]
        return Mention(Kind.PHONE, digits, sc.raw(m), m.span())

    sc.scan(r"(?<!\d)(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}(?!\d)", build)


def _extract_dates(sc: _Scanner, lang: str) -> None:
    def iso(m: re.Match[str]) -> Mention | None:
        return _date(m, sc.raw(m), m["y"], int(m["mo"]), int(m["d"]))

    sc.scan(r"(?<!\d)(?P<y>\d{4})-(?P<mo>\d{1,2})-(?P<d>\d{1,2})(?!\d)", iso)

    if lang == "en":

        def en(m: re.Match[str]) -> Mention | None:
            return _date(m, sc.raw(m), m["y"], EN_MONTHS[m["mo"]], int(m["d"]))

        # Month names are matched case-sensitively so the verb "may" is not a month.
        sc.scan(
            rf"\b(?P<mo>{_EN_MONTH_RE})\.?\s+(?P<d>\d{{1,2}})(?:st|nd|rd|th)?\b(?:,?\s+(?P<y>\d{{4}}))?",
            en,
        )
        sc.scan(
            rf"\b(?P<d>\d{{1,2}})(?:st|nd|rd|th)?\s+(?P<mo>{_EN_MONTH_RE})\b\.?(?:,?\s+(?P<y>\d{{4}}))?",
            en,
        )
    elif lang == "fr":

        def fr(m: re.Match[str]) -> Mention | None:
            day = 1 if m["d"].lower() == "1er" else int(m["d"])
            return _date(m, sc.raw(m), m["y"], FR_MONTHS[m["mo"].lower()], day)

        sc.scan(
            rf"\b(?P<d>1er|\d{{1,2}})\s+(?P<mo>{_FR_MONTH_RE})\b(?:\s+(?P<y>\d{{4}}))?",
            fr,
            re.IGNORECASE,
        )
    else:
        cn_small = "一二三四五六七八九十"

        def zh(m: re.Match[str]) -> Mention | None:
            year = m["y"]
            if year and not year.isdigit():
                year = str(_cn_or_int(year))
            return _date(m, sc.raw(m), year, _cn_or_int(m["mo"]), _cn_or_int(m["d"]))

        sc.scan(
            rf"(?:(?P<y>\d{{4}}|[〇零{cn_small}]{{4}})\s*年\s*)?"
            rf"(?P<mo>\d{{1,2}}|[{cn_small}]{{1,2}})\s*月\s*"
            rf"(?P<d>\d{{1,2}}|[{cn_small}]{{1,3}})\s*[日号號]",
            zh,
        )


def _extract_times(sc: _Scanner, lang: str) -> None:
    if lang == "en":

        def en(m: re.Match[str]) -> Mention | None:
            h, mi = int(m["h"]), int(m["mi"] or 0)
            if not 1 <= h <= 12:
                return None
            pm = m["ap"].lower().startswith("p")
            h24 = (h % 12) + (12 if pm else 0)
            return _time(m, sc.raw(m), h24, mi, h)

        sc.scan(
            r"\b(?P<h>\d{1,2})(?::(?P<mi>\d{2}))?\s*(?P<ap>[ap]\.?\s?m\b\.?)",
            en,
            re.IGNORECASE,
        )
        sc.scan(r"\bnoon\b", lambda m: _time(m, sc.raw(m), 12, 0), re.IGNORECASE)
        sc.scan(r"\bmidnight\b", lambda m: _time(m, sc.raw(m), 0, 0), re.IGNORECASE)
    elif lang == "fr":

        def fr(m: re.Match[str]) -> Mention | None:
            return _time(m, sc.raw(m), int(m["h"]), int(m["mi"] or 0))

        # Hours above 23 ("24 h sur 24", "48 h") fall through to plain numbers.
        sc.scan(r"\b(?P<h>\d{1,2}) ?h ?(?P<mi>\d{2})?\b", fr)
        sc.scan(r"\bmidi\b", lambda m: _time(m, sc.raw(m), 12, 0), re.IGNORECASE)
        sc.scan(r"\bminuit\b", lambda m: _time(m, sc.raw(m), 0, 0), re.IGNORECASE)
    else:
        periods = "|".join(ZH_PERIODS)
        cn_h = "零一二两兩三四五六七八九十"

        def zh(m: re.Match[str]) -> Mention | None:
            # 一点 ("a bit") and 十分 ("very") make bare Chinese-numeral times ambiguous
            # (这一点十分重要). Without a period word, Arabic hour or 半/正/鐘 we need a minute
            # and an hour other than 一.
            explicit = m["p"] or m["h"].isdigit() or m["half"] or m["suffix"]
            if not explicit and (not m["mi"] or m["h"] == "一"):
                return None
            h = _cn_or_int(m["h"])
            mi = 30 if m["half"] else (_cn_or_int(m["mi"]) if m["mi"] else 0)
            period = m["p"]
            h24 = h
            if period in ZH_PERIODS_PM and h < 12:
                if not (period == "中午" and h >= 11):
                    h24 = h + 12
            elif period in ("凌晨", "半夜") and h == 12:
                h24 = 0
            return _time(m, sc.raw(m), h24, mi, h)

        sc.scan(
            rf"(?P<p>{periods})?\s*(?P<h>\d{{1,2}}|[{cn_h}]{{1,3}})\s*[点點]"
            rf"(?:\s*(?P<half>半)|\s*(?P<mi>\d{{1,2}}|[{cn_h}]{{1,3}})\s*分|\s*(?P<suffix>正|钟|鐘))?"
            rf"(?![\d{CN_NUMERAL_CHARS}%])",
            zh,
        )

    # 24-hour clock with a colon, any language.
    sc.scan(
        r"(?<![\d:])(?P<h>\d{1,2}):(?P<mi>\d{2})(?![\d:])",
        lambda m: _time(m, sc.raw(m), int(m["h"]), int(m["mi"])),
    )


def _extract_percents(sc: _Scanner, lang: str) -> None:
    if lang == "en":
        sc.scan(
            rf"(?P<n>{NUM_EN})\s?(?:%|percent\b|per cent\b)",
            lambda m: Mention(Kind.PERCENT, canon(_num_en(m["n"])), sc.raw(m), m.span()),
            re.IGNORECASE,
        )
    elif lang == "fr":
        sc.scan(
            rf"(?P<n>{NUM_FR})\s?(?:%|pour\s?cent\b)",
            lambda m: Mention(Kind.PERCENT, canon(_num_fr(m["n"])), sc.raw(m), m.span()),
            re.IGNORECASE,
        )
    else:
        build = lambda m: Mention(  # noqa: E731
            Kind.PERCENT, canon(parse_cn_number(m["n"])), sc.raw(m), m.span()
        )
        sc.scan(rf"百分之\s*(?P<n>{ZH_RUN})", build)
        sc.scan(rf"(?P<n>{ZH_RUN})\s?%", build)


def _extract_money(sc: _Scanner, lang: str) -> None:
    def money(m: re.Match[str], value: Decimal) -> Mention:
        return Mention(Kind.MONEY, canon(value), sc.raw(m), m.span(), currency_code(m["cur"]))

    mult_en = r"(?:\s?(?P<mult>k|thousand|million|billion|M)\b)?"
    if lang == "en":
        sc.scan(
            rf"(?P<cur>C\$|CA\$|US\$|HK\$|\$|€|£)\s?(?P<n>{NUM_EN}){mult_en}",
            lambda m: money(m, _apply_mult(_num_en(m["n"]), m["mult"])),
        )
        sc.scan(
            rf"(?P<n>{NUM_EN}){mult_en}\s?"
            r"(?P<cur>Canadian dollars|US dollars|dollars?|CAD|USD|euros?|EUR)\b",
            lambda m: money(m, _apply_mult(_num_en(m["n"]), m["mult"])),
            re.IGNORECASE,
        )
    elif lang == "fr":
        mult_fr = r"(?:\s?(?P<mult>k|M|millions?|milliards?|mille)\b)?(?:\s?d[e'’]\s?)?"
        sc.scan(
            rf"(?P<n>{NUM_FR}){mult_fr}\s?"
            r"(?P<cur>\$ ?(?:CA|CAN|US)\b|\$|dollars? (?:canadiens?|américains?|US)\b|dollars?"
            r"|€|euros?|CAD|USD)",
            lambda m: money(m, _apply_mult(_num_fr(m["n"]), m["mult"])),
            re.IGNORECASE,
        )
        # Machine translations sometimes keep the English order ($3 000).
        sc.scan(
            rf"(?P<cur>\$)\s?(?P<n>{NUM_FR})",
            lambda m: money(m, _num_fr(m["n"])),
        )
    else:
        zh_cur = sorted((k for k in CURRENCY_CODES if re.search(r"[\u4e00-\u9fff]", k)), key=len)
        zh_cur_re = "|".join(reversed(zh_cur))
        sc.scan(
            rf"(?P<n>{ZH_RUN})\s?(?P<cur>{zh_cur_re})",
            lambda m: money(m, parse_cn_number(m["n"])),
        )
        sc.scan(
            rf"(?P<cur>C\$|CA\$|US\$|HK\$|\$|€|£)\s?(?P<n>{ZH_RUN})",
            lambda m: money(m, parse_cn_number(m["n"])),
        )


def _extract_numbers(sc: _Scanner, lang: str) -> None:
    def plain(m: re.Match[str], value: Decimal) -> Mention:
        return Mention(Kind.NUMBER, canon(value), sc.raw(m), m.span())

    if lang == "en":
        sc.scan(NUM_EN, lambda m: plain(m, _num_en(m.group(0))))
        words = "|".join(sorted(EN_WORDS, key=len, reverse=True))
        sc.scan(
            rf"\b(?:{words})\b",
            lambda m: plain(m, Decimal(EN_WORDS[m.group(0).lower()])),
            re.IGNORECASE,
        )
    elif lang == "fr":
        sc.scan(NUM_FR, lambda m: plain(m, _num_fr(m.group(0))))
        words = "|".join(sorted(FR_WORDS, key=len, reverse=True))
        sc.scan(
            rf"\b(?:{words})\b",
            lambda m: plain(m, Decimal(FR_WORDS[m.group(0).lower()])),
            re.IGNORECASE,
        )
    else:
        # Runs containing Arabic digits always count; pure Chinese numerals need a classifier
        # after them, or 第 before them.
        sc.scan(
            rf"(?:{ZH_RUN})",
            lambda m: (
                plain(m, parse_cn_number(m.group(0))) if re.search(r"\d", m.group(0)) else None
            ),
        )
        sc.scan(rf"(?:(?<=第)|(?<=第 )){ZH_RUN}", lambda m: plain(m, parse_cn_number(m.group(0))))
        sc.scan(rf"{ZH_RUN}{ZH_CLASSIFIER}", lambda m: plain(m, parse_cn_number(m.group(0))))


def normalise(text: str) -> str:
    """NFKC folds full-width digits, ％ and no-break spaces into ASCII forms."""
    return unicodedata.normalize("NFKC", text)


def extract(text: str, lang: str) -> list[Mention]:
    """Return numeric facts in ``text`` (``lang`` is en, fr, zh or yue), in text order."""
    if lang not in ("en", "fr", "zh", "yue"):
        raise ValueError(f"unsupported language {lang!r}")
    sc = _Scanner(normalise(text))
    _extract_phones(sc)
    _extract_dates(sc, lang)
    _extract_times(sc, lang)
    _extract_percents(sc, lang)
    _extract_money(sc, lang)
    _extract_numbers(sc, lang)
    return sorted(sc.found, key=lambda m: m.span)


# --------------------------------------------------------------------------- comparison


class DiffKind(StrEnum):
    WRONG_VALUE = "wrong_value"  # approved X, reply has Y of the same kind instead
    WRONG_CURRENCY = "wrong_currency"
    MISSING = "missing"  # in approved, not in reply
    UNEXPECTED = "unexpected"  # in reply, not in approved
    LOOSE_MATCH = "loose_match"  # same value, different form (e.g. "$50" vs "50")


@dataclass(frozen=True)
class NumberDiff:
    kind: DiffKind
    approved: Mention | None
    reply: Mention | None
    note: str = ""

    @property
    def trivial(self) -> bool:
        """A bare "1" (often an article or "one of") is too noisy to count as an error."""
        m = self.approved or self.reply
        return (
            m is not None
            and m.kind is Kind.NUMBER
            and m.value == "1"
            and self.kind in (DiffKind.MISSING, DiffKind.UNEXPECTED)
        )


def _dedupe(mentions: list[Mention]) -> list[Mention]:
    seen: dict[tuple[str, str, str | None], Mention] = {}
    for m in mentions:
        seen.setdefault(m.key, m)
    return list(seen.values())


def _same_value(a: Mention, b: Mention) -> bool:
    if a.kind is Kind.DATE and b.kind is Kind.DATE:
        ya, ra = a.value.split("-", 1)
        yb, rb = b.value.split("-", 1)
        return ra == rb and (ya == yb or "????" in (ya, yb))
    return a.value == b.value


def _exact(a: Mention, r: Mention) -> bool:
    if a.kind is not r.kind or not _same_value(a, r):
        return False
    return a.kind is not Kind.MONEY or currencies_compatible(a.currency, r.currency)


def _loose(a: Mention, r: Mention) -> str | None:
    """Return a note if ``a`` and ``r`` agree once their form is ignored."""
    if a.kind is Kind.TIME and r.kind is Kind.NUMBER and r.value in a.alts:
        return "time written as a plain number"
    if a.kind is Kind.NUMBER and r.kind is Kind.TIME and a.value in r.alts:
        return "number written as a time"
    if {a.kind, r.kind} == {Kind.MONEY, Kind.NUMBER} and a.value == r.value:
        return "currency missing" if a.kind is Kind.MONEY else "currency added"
    if {a.kind, r.kind} == {Kind.PERCENT, Kind.NUMBER} and a.value == r.value:
        return "percent sign missing" if a.kind is Kind.PERCENT else "percent sign added"
    return None


def compare(approved: list[Mention], reply: list[Mention]) -> list[NumberDiff]:
    """Diff numeric facts. Duplicates are collapsed: each distinct fact must appear once."""
    a_list, r_list = _dedupe(approved), _dedupe(reply)
    used: set[int] = set()
    diffs: list[NumberDiff] = []
    missing: list[Mention] = []

    def find(pred: Callable[[Mention], object]) -> Iterator[int]:
        return (i for i, r in enumerate(r_list) if pred(r))

    for a in a_list:
        i = next(find(lambda r, a=a: _exact(a, r)), None)
        if i is not None:
            used.add(i)
            continue
        i = next(
            find(
                lambda r, a=a: a.kind is Kind.MONEY and r.kind is Kind.MONEY and _same_value(a, r)
            ),
            None,
        )
        if i is not None:
            used.add(i)
            diffs.append(NumberDiff(DiffKind.WRONG_CURRENCY, a, r_list[i]))
            continue
        i = next(find(lambda r, a=a: _loose(a, r) is not None), None)
        if i is not None:
            used.add(i)
            diffs.append(NumberDiff(DiffKind.LOOSE_MATCH, a, r_list[i], _loose(a, r_list[i]) or ""))
            continue
        missing.append(a)

    unexpected = [
        r for i, r in enumerate(r_list) if i not in used and not any(_exact(a, r) for a in a_list)
    ]

    # Pair leftovers of the same kind: "expected 3000, found 300" reads better than two findings.
    for a in missing:
        j = next((k for k, r in enumerate(unexpected) if r.kind is a.kind), None)
        if j is not None:
            diffs.append(NumberDiff(DiffKind.WRONG_VALUE, a, unexpected.pop(j)))
        else:
            diffs.append(NumberDiff(DiffKind.MISSING, a, None))
    diffs.extend(NumberDiff(DiffKind.UNEXPECTED, None, r) for r in unexpected)
    return diffs
