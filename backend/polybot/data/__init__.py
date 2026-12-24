"""Dataset records, building from the seed, grouped splits and IO."""

from __future__ import annotations

import hashlib
import json
import random
from collections.abc import Iterable
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from polybot.data.perturb import (
    CONTEXT_PERTURBERS,
    PERTURBERS,
    rewrite_closer,
    rewrite_greeting,
)
from polybot.schemas import Dimension, ErrorType, EvalInput, Language, Turn

LANGS = ("fr", "zh", "yue")
Split = Literal["train", "validation", "test"]


class Item(BaseModel):
    id: str
    source_id: str
    language: Language
    conversation: list[Turn] = Field(default_factory=list)
    approved_answer_en: str
    reply: str
    label: Literal["clean", "error"]
    error_type: ErrorType
    dimension: Dimension | None
    generator: str
    human_verified: bool = False
    human_label: Literal["clean", "error"] | None = None
    topic: str | None = None
    dataset: str = "maple"

    @property
    def is_error(self) -> int:
        """Gold label; a fluent speaker's verdict overrides the generator's when present."""
        label = self.human_label or self.label
        return 1 if label == "error" else 0

    def to_input(self) -> EvalInput:
        return EvalInput(
            language=self.language,
            conversation=self.conversation,
            approved_answer_en=self.approved_answer_en,
            reply=self.reply,
        )


def read_jsonl(path: Path) -> list[Item]:
    with path.open(encoding="utf-8") as f:
        return [Item.model_validate_json(line) for line in f if line.strip()]


def write_jsonl(items: Iterable[Item], path: Path) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with path.open("w", encoding="utf-8") as f:
        for it in items:
            f.write(it.model_dump_json() + "\n")
            n += 1
    return n


def dataset_hash(items: list[Item]) -> str:
    h = hashlib.sha256()
    for it in sorted(items, key=lambda x: x.id):
        h.update(it.model_dump_json().encode("utf-8"))
    return h.hexdigest()[:16]


def load_seed(path: Path) -> dict:
    return json.loads(path.read_text("utf-8"))


def _conversation(src: dict, lang: str) -> list[Turn]:
    turns = [Turn(**t) for t in (src.get("conversation") or {}).get(lang, [])]
    turns.append(Turn(role="user", text=src["question"][lang]))
    return turns


def build_items(
    seed: dict,
    *,
    errors_per_source_lang: int = 4,
    seed_value: int = 13,
    translator: str | None = None,
) -> list[Item]:
    """3 clean versions (original + 2 meaning-preserving rewrites) and up to N planted errors
    per (source, language). Errors are planted on a random clean version, so "edited" never
    means "wrong"."""
    rng = random.Random(seed_value)
    translator = translator or seed.get("translator", "unknown")
    items: list[Item] = []
    for src in seed["items"]:
        sid = src["source_id"]
        for lang in LANGS:
            base = src["answer"][lang]
            common = dict(
                source_id=sid,
                language=Language(lang),
                conversation=_conversation(src, lang),
                approved_answer_en=src["answer"]["en"],
                topic=src.get("topic"),
            )
            cleans = [
                (base, f"seed:{src.get('translator', translator)}"),
                (rewrite_greeting(base, lang), "rewrite:greeting+number-format"),
                (rewrite_closer(base, lang), "rewrite:closer"),
            ]
            for k, (text, gen) in enumerate(cleans):
                items.append(
                    Item(id=f"{sid}.{lang}.clean{k}", reply=text, label="clean",
                         error_type=ErrorType.NONE, dimension=None, generator=gen, **common)
                )  # fmt: skip
            ctx = (src.get("context") or {}).get(lang)
            types = list(PERTURBERS) + (list(CONTEXT_PERTURBERS) if ctx else [])
            rng.shuffle(types)
            made = 0
            for et in types:
                if made >= errors_per_source_lang:
                    break
                if et in CONTEXT_PERTURBERS:
                    # Context errors need the original sentence containing the reference.
                    out = CONTEXT_PERTURBERS[et](base, ctx)
                else:
                    host = rng.choice(cleans)[0]
                    out = PERTURBERS[et](host, lang, rng)
                if out is None or out.strip() == "" or out in (c[0] for c in cleans):
                    continue
                items.append(
                    Item(id=f"{sid}.{lang}.{et.value}", reply=out, label="error", error_type=et,
                         dimension=et.dimension, generator=f"perturb:{et.value}", **common)
                )  # fmt: skip
                made += 1
    return items


def split_sources(source_ids: Iterable[str], seed_value: int = 13) -> dict[str, Split]:
    """60/20/20 split grouped by source_id, so versions of one answer never cross splits."""
    ids = sorted(set(source_ids))
    random.Random(seed_value).shuffle(ids)
    n = len(ids)
    n_train, n_val = round(n * 0.6), round(n * 0.2)
    out: dict[str, Split] = {}
    for i, sid in enumerate(ids):
        out[sid] = "train" if i < n_train else ("validation" if i < n_train + n_val else "test")
    return out


def apply_split(items: list[Item], split: Split, seed_value: int = 13) -> list[Item]:
    assign = split_sources((i.source_id for i in items), seed_value)
    return [i for i in items if assign[i.source_id] == split]


def dataset_path(data_dir: Path, name: str = "maple") -> Path:
    return data_dir / "generated" / f"{name}.jsonl"
