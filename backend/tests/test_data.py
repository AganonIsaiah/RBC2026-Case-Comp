import csv
import io
import random

from polybot.data import (
    Item,
    apply_split,
    build_items,
    dataset_hash,
    load_seed,
    read_jsonl,
    split_sources,
    write_jsonl,
)
from polybot.data.perturb import (
    dropped_negation,
    wrong_currency,
    wrong_formality,
    wrong_language_variety,
    wrong_number,
)
from polybot.data.verify import export_csv, import_csv
from polybot.rules import run_rules
from polybot.schemas import ErrorType


def _seed(settings):
    return load_seed(settings.data_dir / "seed" / "maple_seed.json")


def test_grouped_split_never_leaks_a_source(settings):
    items = build_items(_seed(settings))
    by_split = {
        s: {i.source_id for i in apply_split(items, s)} for s in ("train", "validation", "test")
    }
    assert not by_split["train"] & by_split["validation"]
    assert not by_split["train"] & by_split["test"]
    assert not by_split["validation"] & by_split["test"]
    assert set().union(*by_split.values()) == {i.source_id for i in items}


def test_split_is_deterministic_and_roughly_60_20_20():
    ids = [f"s{i}" for i in range(100)]
    a, b = split_sources(ids), split_sources(reversed(ids))
    assert a == b
    counts = {k: list(a.values()).count(k) for k in ("train", "validation", "test")}
    assert counts == {"train": 60, "validation": 20, "test": 20}


def test_build_items_labels_and_errors_differ_from_cleans(settings):
    items = build_items(_seed(settings))
    assert {i.label for i in items} == {"clean", "error"}
    cleans = {(i.source_id, i.language): set() for i in items}
    for i in items:
        if i.label == "clean":
            cleans[(i.source_id, i.language)].add(i.reply)
            assert i.error_type is ErrorType.NONE
    for i in items:
        if i.label == "error":
            assert i.error_type is not ErrorType.NONE
            assert i.reply not in cleans[(i.source_id, i.language)]


def test_build_items_is_reproducible(settings):
    seed = _seed(settings)
    assert dataset_hash(build_items(seed)) == dataset_hash(build_items(seed))


def test_jsonl_round_trip(settings, tmp_path):
    items = build_items(_seed(settings))[:20]
    path = tmp_path / "x.jsonl"
    assert write_jsonl(items, path) == 20
    assert read_jsonl(path) == items


def test_clean_seed_replies_pass_the_rules(settings):
    items = [i for i in build_items(_seed(settings)) if i.id.endswith("clean0")]
    flagged = [i.id for i in items if run_rules(i.to_input(), settings=settings).has_errors]
    assert flagged == []


def test_perturbers_change_text():
    rng = random.Random(1)
    fr = "Vous pouvez envoyer jusqu'à 3 000 $ par jour. Ce service n'est pas payant."
    assert wrong_number(fr, "fr", rng) not in (None, fr)
    assert dropped_negation(fr, "fr", rng) not in (None, fr)
    assert wrong_currency(fr, "fr", rng) not in (None, fr)
    assert wrong_formality(fr, "fr", rng) not in (None, fr)
    zh = "您每天最多可以汇出3,000加元。"
    assert wrong_language_variety(zh, "zh", rng) not in (None, zh)


def test_planted_number_errors_are_caught_by_rules(settings):
    items = [i for i in build_items(_seed(settings)) if i.error_type is ErrorType.WRONG_NUMBER]
    assert items
    caught = sum(run_rules(i.to_input(), settings=settings).has_errors for i in items)
    assert caught / len(items) >= 0.9


def test_verify_csv_round_trip(settings, tmp_path):
    items: list[Item] = build_items(_seed(settings))[:6]
    path = tmp_path / "verify.csv"
    export_csv(items, path)
    text = path.read_text("utf-8-sig")
    assert "perturb:" not in text  # generator labels hidden by default
    labels = ["clean", "error", "", "clean", "error", "bogus"]
    reader = list(csv.reader(io.StringIO(text)))
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(reader[0] + ["verifier_label"])
    for row, lab in zip(reader[1:], labels, strict=True):
        w.writerow(row + [lab])
    path.write_text(out.getvalue(), "utf-8-sig")
    updated, stats = import_csv(items, path)
    assert stats["verified"] == 4 and stats["blank"] == 2
    assert sum(i.human_verified for i in updated) == 4
    assert updated[0].human_label == "clean"
    # The human label wins over the generator label.
    assert updated[1].is_error == 1
