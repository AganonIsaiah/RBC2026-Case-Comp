"""Export pre-computed responses for the static frontend demo (Vercel, no backend).

Runs the real pipeline over the sample chatbot's cases and the UI's example inputs, then writes
one JSON file that the frontend reads when built with ``npm run build:static``. In mock mode every
result is simulated demo data; in live mode the results are real Jev and LLM outputs.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from polybot.api.chatbot import SampleMapleBot
from polybot.bench import latest_payload
from polybot.config import REPO_ROOT, Settings
from polybot.pipeline import Pipeline
from polybot.schemas import EvalInput, Language

EXAMPLES = REPO_ROOT / "frontend" / "src" / "demo" / "examples.json"
DEFAULT_OUT = REPO_ROOT / "frontend" / "public" / "demo.json"


def example_inputs(path: Path = EXAMPLES) -> list[tuple[EvalInput, bool]]:
    """Inputs the Pipeline and Try-it pages offer, each with its force_llm flag."""
    raw = json.loads(path.read_text("utf-8"))
    out: list[tuple[EvalInput, bool]] = []
    for s in raw["pipeline_samples"]:
        inp = EvalInput.model_validate(s["input"])
        out += [(inp, False), (inp, True)]
    ex = raw["try_it"]
    for lang, reply in ex["replies"].items():
        inp = EvalInput(
            language=Language(lang), conversation=[], approved_answer_en=ex["approved"], reply=reply
        )
        out.append((inp, False))
    return out


def count_work(settings: Settings) -> int:
    bot = SampleMapleBot(settings.fixtures_dir / "sample_bot.json")
    return len(bot.cases) * len(Language) + len(example_inputs())


def export_demo(
    settings: Settings, out: Path, progress: Callable[[int, int], None] | None = None
) -> dict:
    pipe = Pipeline.from_settings(settings)
    bot = SampleMapleBot(settings.fixtures_dir / "sample_bot.json")
    total, done = count_work(settings), 0

    def tick() -> None:
        nonlocal done
        done += 1
        if progress:
            progress(done, total)

    evaluations = []
    for inp, force in example_inputs():
        res = pipe.evaluate(inp, force_llm=force).model_dump(mode="json")
        evaluations.append({"force_llm": force, "result": res})
        tick()

    cases: dict[str, dict[str, dict]] = {}
    for sid, case in bot.cases.items():
        for lang in Language:
            inp = EvalInput(
                language=lang,
                conversation=case.conversation[lang.value],
                approved_answer_en=case.approved_answer_en,
                reply=bot.reply(case, lang),
            )
            cases.setdefault(sid, {})[lang.value] = pipe.evaluate(inp).model_dump(mode="json")
            tick()

    data = {
        "generated_utc": datetime.now(UTC).isoformat(),
        "mock": settings.is_mock,
        "meta": {
            "mode": settings.mode,
            "demo_data": settings.is_mock,
            "static": True,
            "llm_model": "mock-llm" if settings.is_mock else settings.llm_model,
            "jev_model": "mock-jev" if settings.is_mock else settings.jev_model,
            "suites": {k: len(v) for k, v in bot.suites.items()},
            "chatbot": bot.name,
        },
        "suites": bot.suites,
        "cases": cases,
        "evaluations": evaluations,
        "benchmark": latest_payload(settings.results_dir),
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), "utf-8")
    return data
