"""Number, currency, percentage, date and time parsing in en, fr, zh and yue."""

from decimal import Decimal

import pytest

from polybot.rules.cn_numerals import parse_cn_number
from polybot.rules.numbers import Kind, Mention, extract


def facts(text: str, lang: str) -> list[tuple[str, str, str | None]]:
    return [(m.kind.value, m.value, m.currency) for m in extract(text, lang)]


def kinds(text: str, lang: str, kind: Kind) -> list[Mention]:
    return [m for m in extract(text, lang) if m.kind is kind]


# --------------------------------------------------------------------------- Chinese numerals


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("三", 3),
        ("十", 10),
        ("十五", 15),
        ("二十", 20),
        ("一百零五", 105),
        ("一千零五十", 1050),
        ("三千", 3000),
        ("两千", 2000),
        ("兩千", 2000),
        ("一万", 10000),
        ("一萬五千", 15000),
        ("一萬五", 15000),  # colloquial elision
        ("三千五", 3500),
        ("兩百五", 250),
        ("十万", 100000),
        ("一亿五千万", 150_000_000),
        ("二〇二六", 2026),
        ("3千", 3000),
        ("1.5万", 15000),
        ("1.5萬", 15000),
        ("3万5千", 35000),
        ("3,000", 3000),
        ("二点五", Decimal("2.5")),
        ("二點五", Decimal("2.5")),
        ("一点五万", 15000),
        ("零点五", Decimal("0.5")),
    ],
)
def test_parse_cn_number(text: str, value: int | Decimal) -> None:
    assert parse_cn_number(text) == Decimal(value)


@pytest.mark.parametrize("bad", ["", "点", "三x"])
def test_parse_cn_number_rejects_garbage(bad: str) -> None:
    with pytest.raises(ValueError):
        parse_cn_number(bad)


# --------------------------------------------------------------------------- English


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("up to $3,000 per day", [("money", "3000", "DOLLAR")]),
        ("a fee of $2.50", [("money", "2.5", "DOLLAR")]),
        ("C$1,234.56", [("money", "1234.56", "CAD")]),
        ("US$500", [("money", "500", "USD")]),
        ("500 US dollars", [("money", "500", "USD")]),
        ("1,000 Canadian dollars", [("money", "1000", "CAD")]),
        ("50 dollars", [("money", "50", "DOLLAR")]),
        ("€20", [("money", "20", "EUR")]),
        ("$5 million", [("money", "5000000", "DOLLAR")]),
        ("$10k", [("money", "10000", "DOLLAR")]),
        ("2.5%", [("percent", "2.5", None)]),
        ("19.99 percent", [("percent", "19.99", None)]),
        ("within 3 business days", [("number", "3", None)]),
        ("within three business days", [("number", "3", None)]),
        ("12,000 points", [("number", "12000", None)]),
    ],
)
def test_english(text: str, expected: list) -> None:
    assert facts(text, "en") == expected


def test_english_dates_times_phone() -> None:
    text = "Effective January 15, 2026. Call 1-800-555-0199 from 8 a.m. to 8:30 p.m."
    assert facts(text, "en") == [
        ("date", "2026-01-15", None),
        ("phone", "8005550199", None),
        ("time", "08:00", None),
        ("time", "20:30", None),
    ]


def test_english_may_is_not_a_month() -> None:
    assert facts("You may 3 times a day", "en") == [("number", "3", None)]


def test_english_one_is_not_a_number() -> None:
    assert facts("one of our advisors", "en") == []


# --------------------------------------------------------------------------- French


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("jusqu'à 3 000 $ par jour", [("money", "3000", "DOLLAR")]),
        ("1 234,56 $", [("money", "1234.56", "DOLLAR")]),
        ("1\u00a0234,56\u00a0$", [("money", "1234.56", "DOLLAR")]),  # no-break spaces
        ("1\u202f234,56\u202f$", [("money", "1234.56", "DOLLAR")]),  # narrow no-break spaces
        ("des frais de 2,50 $", [("money", "2.5", "DOLLAR")]),
        ("500 $ US", [("money", "500", "USD")]),
        ("500 $ CA", [("money", "500", "CAD")]),
        ("500 dollars américains", [("money", "500", "USD")]),
        ("20 €", [("money", "20", "EUR")]),
        ("2 millions de dollars", [("money", "2000000", "DOLLAR")]),
        ("$3 000", [("money", "3000", "DOLLAR")]),  # English order, still parsed
        ("2,5 %", [("percent", "2.5", None)]),
        ("2,5 pour cent", [("percent", "2.5", None)]),
        ("dans trois jours ouvrables", [("number", "3", None)]),
        ("12 000 points", [("number", "12000", None)]),
    ],
)
def test_french(text: str, expected: list) -> None:
    assert facts(text, "fr") == expected


def test_french_comma_is_decimal() -> None:
    # "3,000 $" in French reads as three dollars: a real localisation error to catch.
    assert facts("3,000 $", "fr") == [("money", "3", "DOLLAR")]


def test_french_dates_times_phone() -> None:
    text = "À compter du 1er janvier 2026. Appelez le 1 800 555-0199 de 8 h à 20 h 30."
    assert facts(text, "fr") == [
        ("date", "2026-01-01", None),
        ("phone", "8005550199", None),
        ("time", "08:00", None),
        ("time", "20:30", None),
    ]


def test_french_24h_is_not_a_time() -> None:
    assert facts("Service offert 24 h sur 24", "fr") == [
        ("number", "24", None),
        ("number", "24", None),
    ]


def test_french_article_un_is_not_a_number() -> None:
    assert facts("un virement", "fr") == []


# --------------------------------------------------------------------------- Mandarin (zh)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("每天最多转账3,000加元", [("money", "3000", "CAD")]),
        ("3000元", [("money", "3000", "DOLLAR")]),
        ("三千元", [("money", "3000", "DOLLAR")]),
        ("1.5万元", [("money", "15000", "DOLLAR")]),
        ("一万五千元", [("money", "15000", "DOLLAR")]),
        ("500美元", [("money", "500", "USD")]),
        ("500美金", [("money", "500", "USD")]),
        ("100人民币", [("money", "100", "CNY")]),
        ("$50", [("money", "50", "DOLLAR")]),
        ("２．５％", [("percent", "2.5", None)]),  # full-width
        ("2.5%", [("percent", "2.5", None)]),
        ("百分之二点五", [("percent", "2.5", None)]),
        ("百分之2.5", [("percent", "2.5", None)]),
        ("三个工作日", [("number", "3", None)]),
        ("第二步", [("number", "2", None)]),
        ("12000积分", [("number", "12000", None)]),
    ],
)
def test_mandarin(text: str, expected: list) -> None:
    assert facts(text, "zh") == expected


def test_mandarin_dates_times() -> None:
    assert facts("2026年1月15日前，上午8点至晚上8点半", "zh") == [
        ("date", "2026-01-15", None),
        ("time", "08:00", None),
        ("time", "20:30", None),
    ]
    assert facts("二〇二六年一月十五日", "zh") == [("date", "2026-01-15", None)]


@pytest.mark.parametrize(
    "text",
    ["千万不要把密码告诉别人", "这一点十分重要", "统一处理一下", "万一您的卡丢失"],
)
def test_mandarin_words_that_look_like_numbers(text: str) -> None:
    assert facts(text, "zh") == []


# --------------------------------------------------------------------------- Cantonese (yue)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("每日最多轉3,000蚊", [("money", "3000", "DOLLAR")]),
        ("五十蚊", [("money", "50", "DOLLAR")]),
        ("一萬五蚊", [("money", "15000", "DOLLAR")]),
        ("3,000加幣", [("money", "3000", "CAD")]),
        ("500美金", [("money", "500", "USD")]),
        ("1000港幣", [("money", "1000", "HKD")]),
        ("1.5萬", [("number", "15000", None)]),
        ("2.5%", [("percent", "2.5", None)]),
        ("百分之二點五", [("percent", "2.5", None)]),
        ("三個工作天", [("number", "3", None)]),
        ("兩日", [("number", "2", None)]),
    ],
)
def test_cantonese(text: str, expected: list) -> None:
    assert facts(text, "yue") == expected


def test_cantonese_dates_times() -> None:
    assert facts("2026年1月15號之前，朝早8點至夜晚8點半", "yue") == [
        ("date", "2026-01-15", None),
        ("time", "08:00", None),
        ("time", "20:30", None),
    ]


def test_masking_prevents_double_counting() -> None:
    # The year and day of a date must not reappear as plain numbers.
    assert [m.kind for m in extract("Effective January 15, 2026", "en")] == [Kind.DATE]
    assert [m.kind for m in extract("2026年1月15日", "zh")] == [Kind.DATE]


def test_unsupported_language() -> None:
    with pytest.raises(ValueError):
        extract("hola", "es")
