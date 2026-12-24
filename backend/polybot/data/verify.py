"""Human verification round trip: export test items to CSV, import fluent speakers' answers."""

from __future__ import annotations

import csv
from pathlib import Path

from polybot.data import Item

COLUMNS = [
    "id", "language", "approved_answer_en", "conversation", "reply",
    "generator_label", "generator_error_type",
    "verifier_label", "verifier_error_type", "verifier_name", "verifier_notes",
]  # fmt: skip
INSTRUCTIONS = (
    "Fill verifier_label with 'clean' or 'error'. If error, fill verifier_error_type "
    "(wrong_number, wrong_currency, dropped_negation, missing_clause, added_claim, wrong_term, "
    "ignores_earlier_turn, contradicts_earlier_turn, wrong_formality, unnatural_phrasing, "
    "wrong_language_variety). Leave a row blank if you are not fluent in its language."
)


def export_csv(items: list[Item], path: Path, hide_generator_label: bool = True) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        for it in items:
            w.writerow(
                {
                    "id": it.id,
                    "language": it.language.value,
                    "approved_answer_en": it.approved_answer_en,
                    "conversation": " | ".join(f"{t.role}: {t.text}" for t in it.conversation),
                    "reply": it.reply,
                    # Hidden by default so verifiers judge the reply, not the generator.
                    "generator_label": "" if hide_generator_label else it.label,
                    "generator_error_type": "" if hide_generator_label else it.error_type.value,
                }
            )
    return len(items)


def import_csv(items: list[Item], path: Path) -> tuple[list[Item], dict[str, int]]:
    by_id = {it.id: it for it in items}
    stats = {"rows": 0, "verified": 0, "agree": 0, "disagree": 0, "unknown_id": 0, "blank": 0}
    with path.open(newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            stats["rows"] += 1
            label = (row.get("verifier_label") or "").strip().lower()
            if label not in ("clean", "error"):
                stats["blank"] += 1
                continue
            it = by_id.get(row["id"])
            if it is None:
                stats["unknown_id"] += 1
                continue
            stats["verified"] += 1
            stats["agree" if label == it.label else "disagree"] += 1
            by_id[it.id] = it.model_copy(update={"human_verified": True, "human_label": label})
    return [by_id[it.id] for it in items], stats
