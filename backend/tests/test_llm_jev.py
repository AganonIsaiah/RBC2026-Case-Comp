from types import SimpleNamespace

from polybot.jev import ERROR_CHOICES, build_questions, build_state
from polybot.llm import AnthropicJudge, LLMVerdict
from polybot.schemas import ErrorType, EvalInput, Language, TierStatus

INP = EvalInput(
    language=Language.ZH, conversation=[], approved_answer_en="Fee is $5.", reply="费用为5加元。"
)


def test_jev_questions_cover_every_error_type():
    assert set(ERROR_CHOICES) == {e.value for e in ErrorType}
    q = build_questions()
    assert {"same_meaning", "missing_or_added", "consistent_context", "tone", "error_type"} <= set(
        q
    )
    assert build_state(INP)["chatbot_reply"] == INP.reply


class _FakeMessages:
    def __init__(self, outputs):
        self.outputs = list(outputs)
        self.calls = 0

    def parse(self, **kwargs):  # noqa: ANN003, ANN201
        self.calls += 1
        out = self.outputs.pop(0)
        usage = SimpleNamespace(input_tokens=100, output_tokens=20)
        return SimpleNamespace(stop_reason=out[0], parsed_output=out[1], usage=usage)


def _judge(settings, outputs):
    j = AnthropicJudge(settings)
    fake = _FakeMessages(outputs)
    j._client = SimpleNamespace(messages=fake)
    return j, fake


GOOD = LLMVerdict(
    content="pass", context="pass", ux="pass", error_type="none", reason="ok", suggested_fix=None
)


def test_judge_retries_once_then_succeeds(settings):
    j, fake = _judge(settings, [("max_tokens", None), ("end_turn", GOOD)])
    r = j.judge(INP)
    assert r.status is TierStatus.OK and fake.calls == 2
    assert r.cost_usd > 0


def test_judge_gives_up_after_two_failures(settings):
    j, fake = _judge(settings, [("refusal", None), ("max_tokens", None)])
    r = j.judge(INP)
    assert r.status is TierStatus.FAILED and fake.calls == 2
    assert r.data.get("verdict") is None
