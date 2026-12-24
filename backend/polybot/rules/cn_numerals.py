"""Parse Chinese numerals, including mixed forms like ``1.5萬``, ``3千5百`` and ``一萬五``."""

from __future__ import annotations

import re
from decimal import Decimal

CN_DIGITS: dict[str, int] = {
    "零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "兩": 2, "三": 3, "四": 4,
    "五": 5, "六": 6, "七": 7, "八": 8, "九": 9,
}  # fmt: skip
SMALL_UNITS: dict[str, int] = {"十": 10, "百": 100, "千": 1000}
BIG_UNITS: dict[str, int] = {"万": 10**4, "萬": 10**4, "亿": 10**8, "億": 10**8}
DECIMAL_POINTS = "点點"

CN_DIGIT_CHARS = "".join(CN_DIGITS)
CN_NUMERAL_CHARS = CN_DIGIT_CHARS + "".join(SMALL_UNITS) + "".join(BIG_UNITS)

_TOKEN = re.compile(r"\d+(?:\.\d+)?|.")


def _is_digit_token(t: str) -> bool:
    return t in CN_DIGITS or t[0].isdigit()


def _digit_value(t: str) -> Decimal:
    return Decimal(CN_DIGITS[t]) if t in CN_DIGITS else Decimal(t)


def _parse_integer(tokens: list[str]) -> Decimal:
    total = Decimal(0)
    section = Decimal(0)
    number: Decimal | None = None
    last_unit = 1
    prev_kind = ""  # "digit" | "unit"
    for t in tokens:
        if _is_digit_token(t):
            d = _digit_value(t)
            # Digit-by-digit numerals such as 二〇二六 (2026).
            if prev_kind == "digit" and number is not None and t in CN_DIGITS:
                number = number * 10 + d
            else:
                number = d
            prev_kind = "digit"
        elif t in SMALL_UNITS:
            section += (number if number is not None else Decimal(1)) * SMALL_UNITS[t]
            number = None
            last_unit = SMALL_UNITS[t]
            prev_kind = "unit"
        elif t in BIG_UNITS:
            section += number if number is not None else Decimal(0)
            if section == 0:
                section = Decimal(1)
            total += section * BIG_UNITS[t]
            section = Decimal(0)
            number = None
            last_unit = BIG_UNITS[t]
            prev_kind = "unit"
        else:
            raise ValueError(f"unexpected character {t!r} in Chinese numeral")
    if number is not None:
        # Colloquial elision: 一萬五 = 15000, 三千五 = 3500, 兩百五 = 250.
        trailing_single = tokens and tokens[-1] in CN_DIGITS
        before_last = tokens[-2] if len(tokens) >= 2 else ""
        if trailing_single and before_last in {**SMALL_UNITS, **BIG_UNITS} and last_unit >= 100:
            number = number * last_unit / 10
        section += number
    return total + section


def parse_cn_number(text: str) -> Decimal:
    """Return the value of a Chinese / mixed numeral string.

    >>> parse_cn_number("一萬五千")
    Decimal('15000')
    >>> parse_cn_number("1.5万")
    Decimal('15000.0')
    """
    s = text.replace(",", "").replace(" ", "")
    if not s:
        raise ValueError("empty numeral")
    tokens = _TOKEN.findall(s)
    if any(t in DECIMAL_POINTS for t in tokens):
        i = next(i for i, t in enumerate(tokens) if t in DECIMAL_POINTS)
        int_tokens, rest = tokens[:i], tokens[i + 1 :]
        frac_digits = ""
        j = 0
        while j < len(rest) and _is_digit_token(rest[j]):
            frac_digits += str(_digit_value(rest[j]))
            j += 1
        if not frac_digits:
            raise ValueError(f"decimal point without digits in {text!r}")
        value = (_parse_integer(int_tokens) if int_tokens else Decimal(0)) + Decimal(
            "0." + frac_digits
        )
        for t in rest[j:]:
            if t in SMALL_UNITS:
                value *= SMALL_UNITS[t]
            elif t in BIG_UNITS:
                value *= BIG_UNITS[t]
            else:
                raise ValueError(f"unexpected {t!r} after decimal in {text!r}")
        return value
    return _parse_integer(tokens)
