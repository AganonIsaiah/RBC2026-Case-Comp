"""Command-line entry point: ``uv run polybot ...``."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from pydantic import ValidationError

from polybot.rules import run_rules
from polybot.schemas import EvalInput, Language, Severity, TierResult, Turn

_MARK = {Severity.ERROR: "ERROR", Severity.WARNING: "WARN ", Severity.INFO: "info "}


def _load_input(args: argparse.Namespace) -> EvalInput:
    if args.input:
        raw = sys.stdin.read() if args.input == "-" else Path(args.input).read_text("utf-8")
        return EvalInput.model_validate_json(raw)
    missing = [n for n in ("language", "approved", "reply") if getattr(args, n) is None]
    if missing:
        raise SystemExit(f"error: missing --{', --'.join(missing)} (or pass --input FILE)")
    conversation: list[Turn] = []
    if args.conversation:
        conversation = [
            Turn.model_validate(t) for t in json.loads(Path(args.conversation).read_text("utf-8"))
        ]
    return EvalInput(
        language=Language(args.language),
        conversation=conversation,
        approved_answer_en=args.approved,
        reply=args.reply,
    )


def _print_result(inp: EvalInput, result: TierResult) -> None:
    print(
        f"Tier 1 (rules)  language={inp.language}  status={result.status}  "
        f"{result.latency_ms:.1f} ms  ${result.cost_usd:.4f}"
    )
    checks = result.data.get("checks", {})
    print("Checks: " + ", ".join(f"{k}={v}" for k, v in checks.items()))
    if reason := result.data.get("spelling_skipped"):
        print(f"  spelling: {reason}")

    def fmt(ms: list[dict]) -> str:
        return (
            ", ".join(
                f"{m['kind']}:{m['value']}{' ' + m['currency'] if m['currency'] else ''}"
                for m in ms
            )
            or "-"
        )

    print(f"Numbers in approved: {fmt(result.data.get('approved_numbers', []))}")
    print(f"Numbers in reply:    {fmt(result.data.get('reply_numbers', []))}")
    if not result.findings:
        print("Findings: none")
    else:
        print(f"Findings ({len(result.findings)}):")
        order = {Severity.ERROR: 0, Severity.WARNING: 1, Severity.INFO: 2}
        for f in sorted(result.findings, key=lambda f: order[f.severity]):
            tag = f" [{f.dimension}/{f.error_type}]" if f.error_type else ""
            print(f"  {_MARK[f.severity]} {f.check:<9} {f.message}{tag}")
            if f.expected or f.found:
                print(f"        expected: {f.expected or '-'}   found: {f.found or '-'}")
    if result.error:
        print(f"Errors: {result.error}")
    counts = result.data.get("counts", {})
    verdict = "FLAGGED" if result.has_errors or result.status != "ok" else "no rule errors"
    print(
        f"Summary: {counts.get('error', 0)} error, {counts.get('warning', 0)} warning, "
        f"{counts.get('info', 0)} info -> {verdict} (rules alone never pass a reply)"
    )


def cmd_check(args: argparse.Namespace) -> int:
    try:
        inp = _load_input(args)
    except (ValidationError, ValueError) as e:
        print(f"error: invalid input: {e}", file=sys.stderr)
        return 2
    result = run_rules(inp)
    if args.json:
        print(result.model_dump_json(indent=2))
    else:
        _print_result(inp, result)
    return 1 if result.has_errors or result.status != "ok" else 0


def _settings():  # noqa: ANN202
    from polybot.config import load_settings

    return load_settings()


def _load_items(settings, path: str | None):  # noqa: ANN001, ANN202
    from polybot.data import dataset_path, read_jsonl

    f = Path(path) if path else dataset_path(settings.data_dir)
    if not f.exists():
        raise SystemExit(f"error: {f} not found; run `polybot data build` first")
    return read_jsonl(f)


def cmd_evaluate(args: argparse.Namespace) -> int:
    from polybot.pipeline import Pipeline

    try:
        inp = _load_input(args)
    except (ValidationError, ValueError) as e:
        print(f"error: invalid input: {e}", file=sys.stderr)
        return 2
    res = Pipeline.from_settings(_settings()).evaluate(inp, force_llm=args.force_llm)
    if args.json:
        print(res.model_dump_json(indent=2))
        return 0
    if res.mock:
        print("DEMO DATA: POLYBOT_MODE=mock, Jev and the LLM are simulated.")
    print(f"Recommendation: {res.recommendation.upper()}  (route={res.route})")
    print(f"Reason: {res.route_reason}")
    print(
        "Dimensions: "
        + ", ".join(f"{k}={v}" for k, v in res.dimensions.items())
        + f"  error_type={res.error_type}"
    )
    for t in res.tiers:
        extra = f"  error={t.error}" if t.error else ""
        print(f"  {t.tier:<10} {t.status:<8} {t.latency_ms:8.1f} ms  ${t.cost_usd:.6f}{extra}")
    if res.llm_reason:
        print(f"LLM: {res.llm_reason}")
    print("A human makes the final decision.")
    return 0


def cmd_data_build(args: argparse.Namespace) -> int:
    from collections import Counter

    from polybot.data import apply_split, build_items, dataset_path, load_seed, write_jsonl

    s = _settings()
    seed_file = Path(args.seed) if args.seed else s.data_dir / "seed" / "maple_seed.json"
    items = build_items(
        load_seed(seed_file),
        errors_per_source_lang=args.errors_per_item,
        seed_value=args.random_seed,
    )
    out = Path(args.out) if args.out else dataset_path(s.data_dir)
    write_jsonl(items, out)
    print(f"Wrote {len(items)} items to {out}")
    print("Labels:", dict(Counter(i.label for i in items)))
    print("Error types:", dict(Counter(i.error_type.value for i in items)))
    for sp in ("train", "validation", "test"):
        part = apply_split(items, sp, args.random_seed)
        print(f"{sp:<10} {len(part):4d} items, {len({i.source_id for i in part})} sources")
    if not args.no_fixture:
        from polybot.api.chatbot import build_fixture

        fx = s.fixtures_dir / "sample_bot.json"
        n = build_fixture(load_seed(seed_file), items, fx)
        print(f"Wrote sample chatbot fixture ({n} cases) to {fx}")
    return 0


def cmd_data_samples(args: argparse.Namespace) -> int:
    import random

    s = _settings()
    items = _load_items(s, args.dataset)
    rng = random.Random(args.random_seed)
    lines = ["# Sample items for review", ""]
    for lang in ("fr", "zh", "yue"):
        pool = [i for i in items if i.language.value == lang]
        lines.append(f"## {lang}\n")
        for it in rng.sample(pool, min(args.n, len(pool))):
            lines += [f"**{it.id}** - {it.label} / {it.error_type.value} / {it.generator}", "",
                      f"- Approved (en): {it.approved_answer_en}", f"- Reply: {it.reply}", ""]  # fmt: skip
    text = "\n".join(lines)
    if args.out:
        Path(args.out).write_text(text, "utf-8")
        print(f"Wrote {args.out}")
    else:
        print(text)
    return 0


def cmd_data_export(args: argparse.Namespace) -> int:
    from polybot.data import apply_split
    from polybot.data.verify import INSTRUCTIONS, export_csv

    s = _settings()
    items = apply_split(_load_items(s, args.dataset), args.split)
    out = Path(args.out)
    n = export_csv(items, out, hide_generator_label=not args.show_labels)
    print(f"Exported {n} {args.split} items to {out}\n{INSTRUCTIONS}")
    return 0


def cmd_data_import(args: argparse.Namespace) -> int:
    from polybot.data import dataset_path, write_jsonl
    from polybot.data.verify import import_csv

    s = _settings()
    items = _load_items(s, args.dataset)
    updated, stats = import_csv(items, Path(args.csv))
    write_jsonl(updated, Path(args.dataset) if args.dataset else dataset_path(s.data_dir))
    print(stats)
    print(f"Human-verified items now: {sum(i.human_verified for i in updated)} of {len(updated)}")
    return 0


def cmd_data_flores(args: argparse.Namespace) -> int:
    from polybot.data import write_jsonl
    from polybot.data.flores import build_flores, flores_path

    s = _settings()
    try:
        items = build_flores(args.n)
    except Exception as e:  # noqa: BLE001
        print(f"error: could not download FLORES+ ({e}).\nAccept the terms at "
              "https://huggingface.co/datasets/openlanguagedata/flores_plus and set HF_TOKEN.", file=sys.stderr)  # fmt: skip
        return 2
    write_jsonl(items, flores_path(s.data_dir))
    print(f"Wrote {len(items)} FLORES+ items to {flores_path(s.data_dir)}")
    return 0


def cmd_data_extend(args: argparse.Namespace) -> int:
    from polybot.data.generate import extend_seed

    s = _settings()
    if s.is_mock:
        print(
            "error: generation calls the API; set POLYBOT_MODE=live and ANTHROPIC_API_KEY",
            file=sys.stderr,
        )
        return 2
    src = s.data_dir / "seed" / "maple_seed.json"
    out = Path(args.out) if args.out else s.data_dir / "seed" / "maple_extended.json"
    n = extend_seed(s, src, out, args.total, args.yes)
    print(f"Added {n} answers -> {out}. Build with: polybot data build --seed {out}")
    return 0


def _progress(stage: str, i: int, n: int) -> None:
    if i == n or i % 25 == 0:
        print(f"  {stage}: {i}/{n}", file=sys.stderr)


def cmd_bench(args: argparse.Namespace) -> int:
    import tempfile
    from datetime import datetime

    from polybot.bench import estimate_live_cost, run_benchmark
    from polybot.data import apply_split

    s = _settings()
    items = _load_items(s, args.dataset)
    if s.is_mock and not args.smoke:
        print("error: POLYBOT_MODE=mock. Benchmark metrics are never computed from mock responses.\n"
              "Use POLYBOT_MODE=live for a real run, or --smoke to test the plumbing.", file=sys.stderr)  # fmt: skip
        return 2
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    if args.smoke:
        out = Path(args.out) if args.out else Path(tempfile.mkdtemp(prefix="polybot-smoke-"))
        if (
            s.results_dir.resolve() in out.resolve().parents
            or out.resolve() == s.results_dir.resolve()
        ):
            print("error: smoke runs must not write into results/", file=sys.stderr)
            return 2
    else:
        val = apply_split(items, "validation", args.random_seed)
        test = apply_split(items, "test", args.random_seed) if args.final else []
        est = estimate_live_cost(s, val + test, test if args.final else val)
        print(f"Estimate: {est['jev_calls']} new Jev calls (${est['jev_usd']:.2f}), "
              f"{est['llm_calls']} new LLM calls (${est['llm_usd']:.2f}); total ~US${est['total_usd']:.2f}")  # fmt: skip
        if (
            est["total_usd"] > 2.0
            and not args.yes
            and input("Over US$2. Continue? [y/N] ").strip().lower() != "y"
        ):
            return 1
        out = (
            Path(args.out) if args.out else s.results_dir / f"{stamp}{'' if args.final else '-dev'}"
        )
    m = run_benchmark(
        s,
        items,
        out,
        final=args.final,
        seed=args.random_seed,
        n_boot=args.bootstrap,
        progress=_progress,
    )
    print(f"Wrote {out}  (split={m['split']}, n={m['n_items']}, mock={m['mock']})")
    if args.smoke:
        print("Smoke run: metrics withheld (simulated responses).")
        return 0
    fmt = lambda v: "-" if v is None else f"{v:.3f}"  # noqa: E731
    for key, label in m["systems_labels"].items():
        if key in m["systems"]:
            o = m["systems"][key]["overall"]
            print(f"  {label:<48} P={fmt(o['precision'])} R={fmt(o['recall'])} F1={fmt(o['f1'])} "
                  f"FA={fmt(o['false_alarm_rate'])} $/1k={o['cost_per_1000_usd']:.3f} LLM={o['llm_fraction']:.0%}")  # fmt: skip
    h = m["headline"]
    pct = lambda v: "-" if v is None else f"{v:.0%}"  # noqa: E731
    times = lambda v: "-" if v is None else f"{v:.1f}x"  # noqa: E731
    j, p = h["jev_vs_llm"], h["pipeline_vs_llm"]
    print(
        f"\nJev vs LLM:      {times(j['speedup_median'])} faster (median), "
        f"{pct(j['cost_reduction'])} cheaper, F1 difference {fmt(j['f1_difference'])}"
    )
    print(f"Pipeline vs LLM: {times(p['speedup_median'])} faster (median), "
          f"{pct(p['cost_reduction'])} cheaper, {pct(p['llm_calls_avoided'])} of LLM calls avoided, "
          f"F1 difference {fmt(p['f1_difference'])}")  # fmt: skip
    return 0


def cmd_demo_export(args: argparse.Namespace) -> int:
    from polybot.demo_export import DEFAULT_OUT, count_work, export_demo

    s = _settings()
    out = Path(args.out) if args.out else DEFAULT_OUT
    n = count_work(s)
    if not s.is_mock:
        print(f"Live mode: runs {n} replies through Jev, and the LLM where Jev is unsure "
              "(cached responses are reused).")  # fmt: skip
        if not args.yes and input("Continue? [y/N] ").strip().lower() != "y":
            return 1
    data = export_demo(s, out, progress=lambda i, total: _progress("export", i, total))
    kind = "simulated demo data" if data["mock"] else "real Jev and LLM outputs"
    bench = "included" if data["benchmark"]["available"] else "not yet measured"
    print(f"Wrote {out} ({n} replies, {kind}; benchmark {bench}).")
    print("Build the static site with: cd frontend && npm run build:static")
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    uvicorn.run("polybot.api:app", host=args.host, port=args.port, reload=False)
    return 0


def cmd_reviews_export(args: argparse.Namespace) -> int:
    from polybot.api.store import Store

    s = _settings()
    n = Store(s.db_path).export_decisions(Path(args.out))
    print(f"Exported {n} human decisions to {args.out}.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="polybot", description="Multilingual chatbot reply tester")
    sub = p.add_subparsers(dest="command", required=True)

    def add_input_args(c: argparse.ArgumentParser) -> None:
        c.add_argument("--input", "-i", help="JSON file matching EvalInput, or - for stdin")
        c.add_argument("--language", "-l", choices=[x.value for x in Language])
        c.add_argument("--approved", "-a", help="Approved English answer")
        c.add_argument("--reply", "-r", help="Chatbot reply to test")
        c.add_argument("--conversation", help="JSON file: list of {role, text} earlier turns")
        c.add_argument("--json", action="store_true", help="Print the full result as JSON")

    c = sub.add_parser("check", help="Run tier-1 rule checks on one reply")
    add_input_args(c)
    c.set_defaults(func=cmd_check)

    c = sub.add_parser("evaluate", help="Run one reply through the full pipeline")
    add_input_args(c)
    c.add_argument("--force-llm", action="store_true")
    c.set_defaults(func=cmd_evaluate)

    d = sub.add_parser("data", help="Build and manage datasets").add_subparsers(
        dest="data_cmd", required=True
    )
    c = d.add_parser("build", help="Build the Maple Bank dataset from the seed file")
    c.add_argument("--seed")
    c.add_argument("--out")
    c.add_argument("--errors-per-item", type=int, default=4)
    c.add_argument(
        "--no-fixture", action="store_true", help="Do not rewrite fixtures/sample_bot.json"
    )
    c.add_argument("--random-seed", type=int, default=13)
    c.set_defaults(func=cmd_data_build)
    c = d.add_parser("samples", help="Print N samples per language for review")
    c.add_argument("-n", type=int, default=10)
    c.add_argument("--dataset")
    c.add_argument("--out")
    c.add_argument("--random-seed", type=int, default=7)
    c.set_defaults(func=cmd_data_samples)
    c = d.add_parser("export-verify", help="Export items to CSV for fluent speakers")
    c.add_argument("--out", required=True)
    c.add_argument("--split", default="test", choices=["train", "validation", "test"])
    c.add_argument("--dataset")
    c.add_argument("--show-labels", action="store_true")
    c.set_defaults(func=cmd_data_export)
    c = d.add_parser("import-verify", help="Import verifier answers from CSV")
    c.add_argument("csv")
    c.add_argument("--dataset")
    c.set_defaults(func=cmd_data_import)
    c = d.add_parser("flores", help="Download FLORES+ and build the content-only check set")
    c.add_argument("-n", type=int, default=100)
    c.set_defaults(func=cmd_data_flores)
    c = d.add_parser("extend", help="Generate more answers + translations with the API")
    c.add_argument("--total", type=int, default=150)
    c.add_argument("--out")
    c.add_argument("--yes", action="store_true", help="Skip the >US$2 confirmation")
    c.set_defaults(func=cmd_data_extend)

    c = sub.add_parser("bench", help="Benchmark Jev, the LLM and the pipeline")
    c.add_argument("--dataset")
    c.add_argument(
        "--final", action="store_true", help="Evaluate on the test split (final runs only)"
    )
    c.add_argument(
        "--smoke", action="store_true", help="Mock-mode plumbing test; never writes results/"
    )
    c.add_argument("--out")
    c.add_argument("--yes", action="store_true")
    c.add_argument("--bootstrap", type=int, default=1000)
    c.add_argument("--random-seed", type=int, default=13)
    c.set_defaults(func=cmd_bench)

    d = sub.add_parser("demo", help="Static frontend demo").add_subparsers(
        dest="demo_cmd", required=True
    )
    c = d.add_parser("export", help="Pre-compute responses for the static (Vercel) demo")
    c.add_argument("--out", help="Default: frontend/public/demo.json")
    c.add_argument("--yes", action="store_true", help="Skip the live-mode confirmation")
    c.set_defaults(func=cmd_demo_export)

    c = sub.add_parser("serve", help="Run the API server")
    c.add_argument("--host", default="127.0.0.1")
    c.add_argument("--port", type=int, default=8000)
    c.set_defaults(func=cmd_serve)

    r = sub.add_parser("reviews", help="Human review decisions").add_subparsers(
        dest="reviews_cmd", required=True
    )
    c = r.add_parser("export", help="Export decisions as JSONL training data")
    c.add_argument("--out", required=True)
    c.set_defaults(func=cmd_reviews_export)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
