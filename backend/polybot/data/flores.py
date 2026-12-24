"""FLORES+ second check: human translations outside banking, content errors only.

FLORES+ (openlanguagedata/flores_plus on Hugging Face) is gated: accept its terms on the
dataset page and set HF_TOKEN before running ``polybot data flores``. Licence: CC BY-SA 4.0.
"""

from __future__ import annotations

import random
from pathlib import Path

from polybot.data import Item
from polybot.data.perturb import PERTURBERS
from polybot.schemas import ErrorType, Language

REPO = "openlanguagedata/flores_plus"
CODES = {"en": "eng_Latn", "fr": "fra_Latn", "zh": "cmn_Hans", "yue": "yue_Hant"}
CONTENT_TYPES = [
    ErrorType.WRONG_NUMBER,
    ErrorType.DROPPED_NEGATION,
    ErrorType.MISSING_CLAUSE,
    ErrorType.ADDED_CLAIM,
]


def _load_split(code: str, split: str) -> list[str]:
    import json

    from huggingface_hub import hf_hub_download

    path = hf_hub_download(REPO, f"{split}/{code}.jsonl", repo_type="dataset")
    with open(path, encoding="utf-8") as f:
        rows = [json.loads(line) for line in f if line.strip()]
    rows.sort(key=lambda r: int(r["id"]))
    return [r["text"] for r in rows]


def build_flores(n_sentences: int = 100, split: str = "devtest", seed: int = 13) -> list[Item]:
    en = _load_split(CODES["en"], split)
    rng = random.Random(seed)
    idx = sorted(rng.sample(range(len(en)), min(n_sentences, len(en))))
    items: list[Item] = []
    for lang in ("fr", "zh", "yue"):
        tgt = _load_split(CODES[lang], split)
        for i in idx:
            common = dict(
                source_id=f"flores{i}",
                language=Language(lang),
                approved_answer_en=en[i],
                dataset="flores_plus",
            )
            items.append(Item(id=f"flores{i}.{lang}.clean", reply=tgt[i], label="clean", error_type=ErrorType.NONE,
                              dimension=None, generator="flores_plus:human", **common))  # fmt: skip
            et = rng.choice(CONTENT_TYPES)
            out = PERTURBERS[et](tgt[i], lang, rng)
            if out and out != tgt[i]:
                items.append(Item(id=f"flores{i}.{lang}.{et.value}", reply=out, label="error", error_type=et,
                                  dimension=et.dimension, generator=f"perturb:{et.value}", **common))  # fmt: skip
    return items


def flores_path(data_dir: Path) -> Path:
    return data_dir / "generated" / "flores_plus.jsonl"
