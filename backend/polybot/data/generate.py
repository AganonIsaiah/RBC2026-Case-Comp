"""LLM-backed data generation (needs ANTHROPIC_API_KEY): more approved answers, translations,
and LLM-written variants for error types that rules perturb badly.

The translation model must differ from the judge (enforced in config) and is recorded in each
item's ``generator`` field. Every command prints a cost estimate first and asks before spending
more than US$2.
"""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel

from polybot.config import Settings, llm_cost

TOPICS = ["cards", "transfers", "fees", "fraud", "accounts", "loans"]


class GeneratedAnswer(BaseModel):
    source_id: str
    topic: str
    question_en: str
    answer_en: str
    conversation_en: list[dict] | None = None


class AnswerBatch(BaseModel):
    answers: list[GeneratedAnswer]


class Translation(BaseModel):
    question: str
    answer: str
    conversation: list[dict] | None = None
    context_ref: str | None = None
    context_contra: str | None = None
    context_generic: str | None = None


ANSWER_PROMPT = """Write {n} approved English answers for Maple Bank, a fictional Canadian bank's \
customer-service chatbot, on the topic "{topic}". Each answer is 1-3 sentences and includes \
concrete facts where natural (amounts in CAD with $, percentages, durations, conditions, \
negations). About a third should include a short earlier conversation (user/assistant turns \
before the final question) that the answer refers to. Do not mention any real bank. \
Avoid these existing source_ids: {existing}."""

TRANSLATE_PROMPT = """Translate this Maple Bank customer-service content into {language}.
Rules: French = Canadian French, formal "vous", terms: courriel, NIP, succursale, compte chèques, \
virement électronique, amounts like "3 000 $". Mandarin = Simplified Chinese, formal 您, amounts \
like "3,000加元". Cantonese = written colloquial Cantonese in Traditional Chinese (係, 嘅, 喺, 唔, \
冇, 咗, 啲), 你 not 您, amounts like "3,000蚊". Keep every fact exactly.
If there is an earlier conversation, also give context_ref (a phrase in your answer that depends \
on the earlier turns), context_contra (a replacement that contradicts them) and context_generic \
(a replacement that ignores them).

Content (JSON): {payload}"""


def estimate_cost(model: str, n_calls: int, in_tokens: int, out_tokens: int) -> float:
    return n_calls * llm_cost(model, in_tokens, out_tokens)


def confirm_spend(estimate: float, assume_yes: bool) -> bool:
    print(f"Estimated cost: US${estimate:.2f}")
    if estimate <= 2.0 or assume_yes:
        return True
    return input("This exceeds US$2. Continue? [y/N] ").strip().lower() == "y"


def _client():  # noqa: ANN202
    import anthropic

    return anthropic.Anthropic(timeout=120.0, max_retries=2)


def _parse(settings: Settings, prompt: str, schema: type[BaseModel], max_tokens: int = 8000):  # noqa: ANN202
    resp = _client().messages.parse(
        model=settings.translation_model,
        max_tokens=max_tokens,
        messages=[{"role": "user", "content": prompt}],
        output_format=schema,
    )
    if resp.parsed_output is None:
        raise RuntimeError(f"generation failed: stop_reason={resp.stop_reason}")
    return resp.parsed_output


def generate_answers(settings: Settings, seed: dict, target_total: int) -> list[dict]:
    existing = {it["source_id"] for it in seed["items"]}
    need = max(0, target_total - len(existing))
    per_topic = -(-need // len(TOPICS)) if need else 0
    new: list[dict] = []
    for topic in TOPICS:
        if len(new) >= need:
            break
        batch = _parse(
            settings,
            ANSWER_PROMPT.format(n=per_topic, topic=topic, existing=", ".join(sorted(existing))),
            AnswerBatch,
        )
        for a in batch.answers[:per_topic]:
            if a.source_id in existing:
                continue
            existing.add(a.source_id)
            new.append(a.model_dump())
    return new[:need]


def translate_answer(settings: Settings, ans: dict) -> dict:
    names = {
        "fr": "French (Canada)",
        "zh": "Mandarin, Simplified Chinese",
        "yue": "Cantonese, Traditional Chinese",
    }
    payload = {
        "question": ans["question_en"],
        "answer": ans["answer_en"],
        "conversation": ans.get("conversation_en"),
    }
    item = {
        "source_id": ans["source_id"],
        "topic": ans["topic"],
        "question": {"en": ans["question_en"]},
        "answer": {"en": ans["answer_en"]},
        "translator": settings.translation_model,
    }
    convo = {"en": ans["conversation_en"]} if ans.get("conversation_en") else None
    ctx: dict = {}
    for lang, name in names.items():
        t = _parse(
            settings,
            TRANSLATE_PROMPT.format(language=name, payload=json.dumps(payload, ensure_ascii=False)),
            Translation,
            4000,
        )
        item["question"][lang] = t.question
        item["answer"][lang] = t.answer
        if convo is not None and t.conversation:
            convo[lang] = t.conversation
        if (
            t.context_ref
            and t.context_ref in t.answer
            and t.context_contra
            and t.context_generic is not None
        ):
            ctx[lang] = {
                "ref": t.context_ref,
                "contra": t.context_contra,
                "generic": t.context_generic,
            }
    if convo and all(k in convo for k in ("fr", "zh", "yue")):
        item["conversation"] = convo
    if len(ctx) == 3:
        item["context"] = ctx
    return item


def extend_seed(
    settings: Settings, seed_path: Path, out_path: Path, target_total: int, assume_yes: bool
) -> int:
    seed = json.loads(seed_path.read_text("utf-8"))
    need = max(0, target_total - len(seed["items"]))
    if need == 0:
        print("Seed already has enough answers.")
        return 0
    # ~6 answers per call, then 3 translation calls per answer.
    est = estimate_cost(settings.translation_model, -(-need // 6), 800, 3000) + estimate_cost(
        settings.translation_model, need * 3, 900, 600
    )
    if not confirm_spend(est, assume_yes):
        return 0
    answers = generate_answers(settings, seed, target_total)
    extended = dict(seed)
    extended["items"] = list(seed["items"])
    for i, ans in enumerate(answers, 1):
        extended["items"].append(translate_answer(settings, ans))
        print(f"translated {i}/{len(answers)}: {ans['source_id']}")
    extended["generated_by"] = settings.translation_model
    out_path.write_text(json.dumps(extended, ensure_ascii=False, indent=1), "utf-8")
    return len(answers)
