from polybot.bench import headline
from polybot.bench.metrics import best_f1_threshold, bootstrap_ci, classification, pr_auc
from polybot.router import JevRouter, Signals


def test_classification_basics():
    m = classification([1, 1, 0, 0], [1, 0, 1, 0])
    assert m["precision"] == 0.5 and m["recall"] == 0.5 and m["false_alarm_rate"] == 0.5
    assert classification([0, 0], [0, 0])["precision"] is None


def test_scores():
    y = [0, 0, 1, 1]
    assert pr_auc(y, [0.1, 0.2, 0.8, 0.9]) == 1.0
    assert pr_auc(y, [0.9, 0.8, 0.2, 0.1]) < 0.6
    assert pr_auc([1, 1], [0.1, 0.2]) is None
    assert best_f1_threshold(y, [0.1, 0.2, 0.8, 0.9]) == 0.8


def test_bootstrap_resamples_whole_groups():
    groups = ["a", "a", "b", "b", "c", "c"]
    ci = bootstrap_ci(groups, [1, 0, 1, 0, 1, 0], [1, 0, 1, 0, 1, 0], n_boot=50)
    assert ci["recall"] == [1.0, 1.0]


def _sig(**kw) -> Signals:  # noqa: ANN003
    base = dict(
        rules_ok=True, rules_errors=0, rules_warnings=0, jev_ok=True, jev_same=0.95,
        jev_missing=0.05, jev_consistent=0.95, jev_tone=0.9, jev_p_none=0.9,
    )  # fmt: skip
    return Signals(**{**base, **kw})


def test_router_escalates_only_on_low_jev_confidence():
    r = JevRouter()
    assert r.decide(_sig()).route == "pass"
    assert r.decide(_sig(jev_same=0.1)).route == "fail"
    assert r.decide(_sig(rules_errors=1)).route == "fail"
    assert r.decide(_sig(jev_same=0.5)).route == "llm"
    assert r.decide(_sig(jev_ok=False)).route == "llm"
    assert r.decide(_sig(rules_ok=False)).route == "llm"


def _overall(f1, lat, cost, llm=0.0):  # noqa: ANN001, ANN202
    return {"overall": {"f1": f1, "latency_median_ms": lat, "cost_per_1000_usd": cost,
                        "llm_fraction": llm}}  # fmt: skip


def test_headline_speedup_and_savings():
    h = headline({
        "jev_only": _overall(0.8, 200, 0.04),
        "llm_all": _overall(0.9, 1000, 1.0, 1.0),
        "pipeline": _overall(0.88, 300, 0.25, 0.2),
        "rules_only": _overall(0.5, 1, 0.0),
    })  # fmt: skip
    assert h["jev_vs_llm"]["speedup_median"] == 5.0
    assert abs(h["jev_vs_llm"]["cost_reduction"] - 0.96) < 1e-9
    assert abs(h["pipeline_vs_llm"]["llm_calls_avoided"] - 0.8) < 1e-9


def test_mock_benchmark_is_flagged_and_never_served(settings):
    from polybot.bench import latest_results, run_benchmark
    from polybot.data import build_items, load_seed

    seed = load_seed(settings.data_dir / "seed" / "maple_seed.json")
    seed = {**seed, "items": seed["items"][:15]}
    out = settings.results_dir / "20260101-000000"
    m = run_benchmark(settings, build_items(seed), out, final=False, n_boot=10)
    assert m["mock"] is True
    assert set(m["systems"]) == {"rules_only", "jev_only", "llm_all", "pipeline"}
    assert "jev_vs_llm" in m["headline"]
    assert (out / "metrics.json").exists() and (out / "predictions.csv").exists()
    assert latest_results(settings.results_dir) is None
