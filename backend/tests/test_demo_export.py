import json

from polybot.demo_export import count_work, example_inputs, export_demo


def test_export_covers_examples_and_every_case(settings, tmp_path):
    out = tmp_path / "demo.json"
    data = export_demo(settings, out)
    saved = json.loads(out.read_text("utf-8"))
    assert saved["mock"] is True and saved["meta"]["static"] is True
    assert len(saved["evaluations"]) == len(example_inputs())
    n_cases = sum(len(v) for v in saved["cases"].values())
    assert n_cases + len(saved["evaluations"]) == count_work(settings)
    ids = {sid for ids in saved["suites"].values() for sid in ids}
    assert ids <= set(saved["cases"])
    assert saved["benchmark"]["available"] is False  # mock results are never served
    assert data["generated_utc"]


def test_forced_examples_include_the_llm(settings, tmp_path):
    data = export_demo(settings, tmp_path / "demo.json")
    forced = [e["result"] for e in data["evaluations"] if e["force_llm"]]
    assert forced and all(any(t["tier"] == "llm" for t in r["tiers"]) for r in forced)
