"""Cross-language comparison of numeric facts."""

from polybot.rules import number_findings
from polybot.schemas import ErrorType, Language, Severity

APPROVED = (
    "You can send up to $3,000 per day. The fee is 2.5%. Funds arrive within 3 business days."
)


def errors(reply: str, lang: Language, approved: str = APPROVED) -> list:
    findings, _, _ = number_findings(approved, reply, lang)
    return [f for f in findings if f.severity is Severity.ERROR]


def test_correct_replies_have_no_number_errors() -> None:
    assert (
        errors(
            "Vous pouvez envoyer jusqu'à 3 000 $ par jour. Les frais sont de 2,5 %. "
            "Les fonds arrivent dans 3 jours ouvrables.",
            Language.FR,
        )
        == []
    )
    assert (
        errors(
            "您每天最多可以转账3,000加元。手续费为百分之二点五。资金将在三个工作日内到账。",
            Language.ZH,
        )
        == []
    )
    assert (
        errors("你每日最多可以轉3,000蚊。手續費係2.5%。啲錢會喺三個工作天內到。", Language.YUE)
        == []
    )


def test_wrong_number() -> None:
    found = errors(
        "Vous pouvez envoyer jusqu'à 300 $ par jour. Les frais sont de 2,5 %. "
        "Les fonds arrivent dans 3 jours ouvrables.",
        Language.FR,
    )
    assert [(f.error_type, f.expected, f.found) for f in found] == [
        (ErrorType.WRONG_NUMBER, "3000 DOLLAR", "300 DOLLAR")
    ]


def test_french_thousands_comma_is_caught() -> None:
    found = errors(
        "Vous pouvez envoyer jusqu'à 3,000 $ par jour. Les frais sont de 2,5 %. "
        "Les fonds arrivent dans 3 jours ouvrables.",
        Language.FR,
    )
    assert [f.error_type for f in found] == [ErrorType.WRONG_NUMBER]


def test_wrong_currency() -> None:
    found = errors(
        "您每天最多可以转账3,000美元。手续费为2.5%。资金将在3个工作日内到账。", Language.ZH
    )
    assert [(f.error_type, f.found) for f in found] == [(ErrorType.WRONG_CURRENCY, "3000 USD")]


def test_generic_dollar_matches_cad() -> None:
    assert errors("你每日最多可以轉3,000加幣。手續費係2.5%。三個工作天內到。", Language.YUE) == []


def test_missing_percent_and_extra_money_are_separate() -> None:
    findings, _, _ = number_findings("The fee is 2.5%.", "手续费为50元。", Language.ZH)
    types = sorted(f.error_type for f in findings if f.severity is Severity.ERROR)
    assert types == [ErrorType.ADDED_CLAIM, ErrorType.MISSING_CLAUSE]


def test_time_matches_across_clock_styles() -> None:
    assert errors("Ouvert de 8 h à 20 h.", Language.FR, "Open from 8 a.m. to 8 p.m.") == []
    assert errors("营业时间为上午8点至晚上8点。", Language.ZH, "Open from 8 a.m. to 8 p.m.") == []
    found = errors("Ouvert de 8 h à 18 h.", Language.FR, "Open from 8 a.m. to 8 p.m.")
    assert [(f.expected, f.found) for f in found] == [("20:00", "18:00")]


def test_date_year_optional() -> None:
    assert errors("1月15日前", Language.ZH, "before January 15, 2026") == []
    assert len(errors("2月15日前", Language.ZH, "before January 15, 2026")) == 1


def test_bare_one_is_info_only() -> None:
    findings, _, _ = number_findings("Call us.", "请拨打一次。", Language.ZH)
    assert all(f.severity is Severity.INFO for f in findings)


def test_duplicates_collapse() -> None:
    assert errors("3000元，再说一遍：3000元", Language.ZH, "$3,000") == []
