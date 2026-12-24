"""Chatbot under test. ``SampleMapleBot`` returns stored replies, some with planted errors.

To test a real bot, implement ``ChatbotAdapter.reply`` (e.g. call its HTTP API) and pass it to
the run endpoint's factory.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from polybot.schemas import Language, Turn


@dataclass(frozen=True)
class BotCase:
    source_id: str
    topic: str
    approved_answer_en: str
    conversation: dict[str, list[Turn]]  # earlier turns + the question, per language


class ChatbotAdapter(Protocol):
    name: str

    def reply(self, case: BotCase, language: Language) -> str: ...


class SampleMapleBot:
    name = "sample-maple-bot"

    def __init__(self, fixture: Path) -> None:
        raw = json.loads(fixture.read_text("utf-8"))
        self.replies = {
            (c["source_id"], lang): r["reply"]
            for c in raw["cases"]
            for lang, r in c["replies"].items()
        }
        self.planted = {
            (c["source_id"], lang): r["planted_error"]
            for c in raw["cases"]
            for lang, r in c["replies"].items()
        }
        self.cases = {
            c["source_id"]: BotCase(
                source_id=c["source_id"],
                topic=c["topic"],
                approved_answer_en=c["approved_answer_en"],
                conversation={
                    lang: [Turn(**t) for t in turns] for lang, turns in c["conversation"].items()
                },
            )
            for c in raw["cases"]
        }
        self.suites: dict[str, list[str]] = raw["suites"]

    def reply(self, case: BotCase, language: Language) -> str:
        return self.replies[(case.source_id, language.value)]


def build_fixture(
    seed: dict, items: list, out: Path, error_rate: float = 0.35, seed_value: int = 5
) -> int:
    """Write the sample bot fixture from the seed and generated dataset items."""
    import random

    rng = random.Random(seed_value)
    by_key: dict[tuple[str, str], list] = {}
    for it in items:
        by_key.setdefault((it.source_id, it.language.value), []).append(it)
    cases = []
    for src in seed["items"]:
        sid = src["source_id"]
        convo, replies = {}, {}
        for lang in ("fr", "zh", "yue"):
            turns = list((src.get("conversation") or {}).get(lang, []))
            turns.append({"role": "user", "text": src["question"][lang]})
            convo[lang] = turns
            pool = by_key.get((sid, lang), [])
            errors = [i for i in pool if i.label == "error"]
            if errors and rng.random() < error_rate:
                pick = rng.choice(errors)
            else:
                pick = next(i for i in pool if i.id.endswith(".clean0"))
            replies[lang] = {"reply": pick.reply, "planted_error": pick.error_type.value}
        cases.append({"source_id": sid, "topic": src["topic"], "approved_answer_en": src["answer"]["en"],
                      "conversation": convo, "replies": replies})  # fmt: skip
    ids = [c["source_id"] for c in cases]
    suites = {
        "smoke": ids[::3],
        "full": ids,
        "conversations": [s["source_id"] for s in seed["items"] if s.get("conversation")],
        **{
            f"topic:{t}": [s["source_id"] for s in seed["items"] if s["topic"] == t]
            for t in sorted({s["topic"] for s in seed["items"]})
        },
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"note": "Sample Maple Bank bot replies (synthetic). 'planted_error' is the answer key; the UI does not show it.",
                               "cases": cases, "suites": suites}, ensure_ascii=False, indent=1), "utf-8")  # fmt: skip
    return len(cases)
