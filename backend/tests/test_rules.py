"""Glossary, language/variety, formality and the tier-1 runner."""

from pathlib import Path

import pytest

from polybot.cli import main
from polybot.config import REPO_ROOT, Settings
from polybot.rules import run_rules
from polybot.rules.glossary import check_glossary, load_glossary
from polybot.rules.language import check_formality, check_language
from polybot.schemas import ErrorType, EvalInput, Finding, Language, Severity, TierStatus

GLOSSARY = load_glossary(REPO_ROOT / "data" / "glossary.json")
SETTINGS = Settings(mode="mock", spellcheck="auto", data_dir=REPO_ROOT / "data", llm_model="x")


def types(findings: list[Finding], min_sev: Severity = Severity.WARNING) -> set[ErrorType | None]:
    rank = {Severity.INFO: 0, Severity.WARNING: 1, Severity.ERROR: 2}
    return {f.error_type for f in findings if rank[f.severity] >= rank[min_sev]}


# --------------------------------------------------------------------------- glossary


def test_glossary_term_present() -> None:
    assert (
        check_glossary(
            "Lock your debit card in the mobile app.",
            "Verrouillez votre carte de débit dans l'application mobile.",
            Language.FR,
            GLOSSARY,
        )
        == []
    )


def test_glossary_term_missing() -> None:
    f = check_glossary(
        "Your savings account earns interest.", "您的账户会产生利息。", Language.ZH, GLOSSARY
    )
    assert [x.error_type for x in f] == [ErrorType.WRONG_TERM]
    assert f[0].expected == "储蓄账户"


def test_glossary_avoid_term() -> None:
    f = check_glossary("Enter your PIN.", "Entrez votre PIN.", Language.FR, GLOSSARY)
    assert {x.message.split(" ")[0] for x in f} == {"Required", "Avoided"}


def test_glossary_acronym_is_case_sensitive() -> None:
    assert check_glossary("Pin the card to your fridge.", "", Language.ZH, GLOSSARY) == []


# --------------------------------------------------------------------------- language / variety


def test_french_ok() -> None:
    assert check_language("Vous pouvez envoyer un virement depuis votre compte.", Language.FR) == []


def test_french_reply_in_english() -> None:
    assert ErrorType.WRONG_LANGUAGE_VARIETY in types(
        check_language("You can send a transfer from your account.", Language.FR)
    )


def test_french_untranslated_sentence() -> None:
    f = check_language(
        "Vous pouvez envoyer un virement. Please call us if you have any questions.", Language.FR
    )
    assert [x.error_type for x in f] == [ErrorType.UNNATURAL_PHRASING]


def test_zh_simplified_ok() -> None:
    assert types(check_language("您可以在手机银行中冻结您的信用卡。", Language.ZH)) == set()


def test_zh_traditional_flagged() -> None:
    assert ErrorType.WRONG_LANGUAGE_VARIETY in types(
        check_language("您可以在手機銀行中凍結您的信用卡，這個服務沒有費用。", Language.ZH)
    )


def test_zh_cantonese_flagged() -> None:
    assert ErrorType.WRONG_LANGUAGE_VARIETY in types(
        check_language("你可以喺手机银行度冻结张信用卡。", Language.ZH)
    )


def test_yue_colloquial_ok() -> None:
    assert (
        types(check_language("你可以喺手機銀行度凍結張信用卡，唔使收費。", Language.YUE)) == set()
    )


def test_yue_mandarin_style_flagged() -> None:
    f = check_language("您可以在手機銀行中凍結您的信用卡，這個服務是免費的。", Language.YUE)
    assert any(
        x.error_type is ErrorType.WRONG_LANGUAGE_VARIETY
        and x.severity is Severity.ERROR
        and x.found == "Mandarin"
        for x in f
    )


def test_yue_simplified_flagged() -> None:
    f = check_language("你可以喺手机银行度冻结张信用卡，唔使收费。", Language.YUE)
    assert any(x.found == "Simplified" for x in f)


def test_chinese_reply_in_english() -> None:
    assert ErrorType.WRONG_LANGUAGE_VARIETY in types(
        check_language("Please call us.", Language.YUE)
    )


def test_empty_reply() -> None:
    assert check_language("  ", Language.FR)[0].severity is Severity.ERROR


# --------------------------------------------------------------------------- formality


@pytest.mark.parametrize(
    ("reply", "lang", "flagged"),
    [
        ("Tu peux verrouiller ta carte.", Language.FR, True),
        ("Vous pouvez verrouiller votre carte.", Language.FR, False),
        ("你可以冻结你的卡。", Language.ZH, True),
        ("您可以冻结您的卡。", Language.ZH, False),
        ("你可以凍結張卡。", Language.YUE, False),  # 你 is normal in Cantonese service
    ],
)
def test_formality(reply: str, lang: Language, flagged: bool) -> None:
    assert bool(check_formality(reply, lang)) is flagged


# --------------------------------------------------------------------------- runner


def test_run_rules_clean_reply() -> None:
    r = run_rules(
        EvalInput(
            language=Language.FR,
            approved_answer_en="The annual fee for this credit card is $120.",
            reply="Les frais annuels de cette carte de crédit sont de 120 $.",
        ),
        settings=SETTINGS,
    )
    assert r.status is TierStatus.OK
    assert not r.has_errors
    assert r.data["checks"]["spelling"] == "skipped"
    assert r.cost_usd == 0 and r.latency_ms >= 0


def test_run_rules_flags_errors() -> None:
    r = run_rules(
        EvalInput(
            language=Language.YUE,
            approved_answer_en="The annual fee for this credit card is $120.",
            reply="這張信用卡的年費是200美元。",
        ),
        settings=SETTINGS,
    )
    assert r.has_errors
    assert {ErrorType.WRONG_NUMBER, ErrorType.WRONG_LANGUAGE_VARIETY} <= types(r.findings)


class _Broken:
    name = "broken"

    def check(self, text: str) -> list[Finding]:
        raise RuntimeError("boom")


def test_failed_check_is_never_a_pass() -> None:
    r = run_rules(
        EvalInput(language=Language.FR, approved_answer_en="Hi.", reply="Bonjour."),
        settings=SETTINGS,
        spellers={Language.FR: _Broken()},
    )
    assert r.status is TierStatus.FAILED
    assert r.data["checks"]["spelling"] == "failed"
    assert "boom" in (r.error or "")


def test_spellcheck_on_without_backend_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    import polybot.rules.spelling as sp

    monkeypatch.setattr(sp, "_available", lambda module: False)
    s = Settings(mode="mock", spellcheck="on", data_dir=REPO_ROOT / "data", llm_model="x")
    r = run_rules(
        EvalInput(language=Language.FR, approved_answer_en="Hi.", reply="Bonjour."), settings=s
    )
    assert r.status is TierStatus.FAILED


# --------------------------------------------------------------------------- CLI


def test_cli_check(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["check", "-l", "zh", "-a", "The fee is $15.", "-r", "手续费为15元。"])
    out = capsys.readouterr().out
    assert code == 0
    assert "money:15 DOLLAR" in out


def test_cli_json_input(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    f = tmp_path / "in.json"
    f.write_text(
        EvalInput(
            language=Language.FR,
            approved_answer_en="The fee is $15.",
            reply="Les frais sont de 5 $.",
        ).model_dump_json(),
        encoding="utf-8",
    )
    assert main(["check", "--input", str(f), "--json"]) == 1
    assert '"wrong_number"' in capsys.readouterr().out
