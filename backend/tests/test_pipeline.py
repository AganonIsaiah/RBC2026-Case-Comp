import time

from polybot.pipeline import Pipeline
from polybot.schemas import EvalInput, Language, TierResult, TierStatus
from polybot.tiers import run_tier

APPROVED = "You can send up to $3,000 per day by e-transfer. Each e-transfer is free."
CLEAN = "Vous pouvez envoyer jusqu'à 3 000 $ par jour par virement électronique. Chaque virement est gratuit."
WRONG = "Vous pouvez envoyer jusqu'à 300 $ par jour par virement électronique. Chaque virement est gratuit."


def inp(reply: str) -> EvalInput:
    return EvalInput(
        language=Language.FR, conversation=[], approved_answer_en=APPROVED, reply=reply
    )


def test_run_tier_turns_exceptions_and_timeouts_into_results():
    def boom() -> TierResult:
        raise RuntimeError("down")

    def slow() -> TierResult:
        time.sleep(0.5)
        return TierResult(tier="x", status=TierStatus.OK)

    r = run_tier("x", boom, 1)
    assert r.status is TierStatus.FAILED and "down" in (r.error or "")
    r = run_tier("x", slow, 0.05)
    assert r.status is TierStatus.TIMEOUT


def test_wrong_number_fails(settings):
    pipe = Pipeline.from_settings(settings)
    r = pipe.evaluate(inp(WRONG))
    assert r.recommendation == "fail"
    assert r.dimensions["content"] == "fail"
    assert r.mock is True


def test_every_tier_reports_status_latency_cost(settings):
    pipe = Pipeline.from_settings(settings)
    r = pipe.evaluate(inp(CLEAN), force_llm=True)
    assert [t.tier for t in r.tiers] == ["rules", "jev", "llm"]
    for t in r.tiers:
        assert t.status is TierStatus.OK
        assert t.latency_ms >= 0 and t.cost_usd >= 0


class _BrokenJudge:
    def judge(self, inp):  # noqa: ANN001, ANN201
        raise RuntimeError("API down")


class _BrokenJev:
    def score(self, inp):  # noqa: ANN001, ANN201
        raise RuntimeError("Jev down")


def test_failed_llm_is_unresolved_never_pass(settings):
    pipe = Pipeline.from_settings(settings)
    pipe.judge = _BrokenJudge()
    r = pipe.evaluate(inp(CLEAN), force_llm=True)
    assert r.recommendation == "unresolved"
    assert r.tier("llm").status is TierStatus.FAILED


def test_failed_jev_routes_to_llm(settings):
    pipe = Pipeline.from_settings(settings)
    pipe.jev = _BrokenJev()
    r = pipe.evaluate(inp(CLEAN))
    assert r.route == "llm"
    assert r.tier("jev").status is TierStatus.FAILED
    assert r.tier("llm") is not None
