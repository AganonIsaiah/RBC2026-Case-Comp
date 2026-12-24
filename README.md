# PolyBot

**An automated QA layer for multilingual banking chatbots.** PolyBot checks a chatbot's French, Mandarin and Cantonese replies against the approved English answer, for content, context and user experience. Cheap Python rule checks run first, then Jev scores each translation. The paid LLM judge is only called when Jev isn't confident, and a human makes the final call.

This is my upload of our team's submission to the **RBC Quest Case Competition (November 2026)**, where our 3-person team placed **top 5**.

> Not affiliated with or endorsed by RBC. The app uses a fictional bank, Maple Bank, and synthetic data only. No RBC data, logos or customer information are included.

## Contents

- [The case](#the-case)
- [Our approach](#our-approach)
- [Results](#results)
- [How the pipeline works](#how-the-pipeline-works)
- [The app](#the-app)
- [Running it](#running-it)
- [Benchmark](#benchmark)
- [Static demo on Vercel](#static-demo-on-vercel)
- [How the data was made](#how-the-data-was-made)
- [Project structure](#project-structure)
- [Limitations](#limitations)
- [What production would need](#what-production-would-need)
- [Attribution](#attribution)

## The case

The competition prompt, **"PolyBot Agent"**:

> RBC has conversational applications in our advice centre that need to work well across multiple languages including French, Cantonese, and Mandarin. Right now, testing whether the content, context, and user experience are accurate in each language is done manually and takes a lot of time. We need an automated testing bot that can quickly verify that everything works correctly across all these different languages.

## Our approach

Running an LLM over every reply would work, but it is slow and expensive at the volume a bank's advice centre produces. Most replies are fine, and most errors are either easy to spot mechanically (a wrong amount) or clearly visible to a cheaper model. So PolyBot checks each reply in tiers, from cheapest to most expensive, and stops as soon as it is confident:

1. **Python rule checks** catch the mechanical errors for free: wrong numbers, amounts, percentages or currencies, missing banking terms, Mandarin written where Cantonese was expected, and the wrong level of formality.
2. **Jev** ([TypeSafe](https://docs.typesafe.ai)) scores the translation in a single request: does it mean the same thing, is anything missing or added, does it fit the conversation, is the tone right, and what is the main error, if any. Jev is much faster and cheaper than an LLM.
3. **An LLM judge** is called only when Jev isn't confident either way. It returns a structured verdict for content, context and UX, a reason and a suggested fix.
4. **A human reviewer** makes the final decision in a review queue that puts the replies most likely to be wrong first.

The goal for testers is to stop reading every reply in three languages and spend their time on the replies the system flags.

## Results

A development run on **147 replies** (the validation split: 7 source answers in 3 languages, with clean and planted-error versions), using real Jev (`jev-1.16.0`) and LLM (`claude-haiku-5-5`) calls. Every number below comes from [`results/20261224-140705-dev/`](results/20261224-140705-dev/).

**Headline**

| | Faster (median latency) | Cheaper per reply | F1 difference vs LLM |
|---|---|---|---|
| **Jev** vs an LLM on every reply | **21×** (93 ms vs 1.98 s) | **85%** | −0.088 |
| **Pipeline** vs an LLM on every reply | **19×** | **55%** | −0.026 |

The pipeline avoided **73% of LLM calls** while staying within about 0.03 F1 of running the LLM on every reply.

**All systems**

| System | Precision | Recall | F1 | False alarms | Median latency | Cost / 1,000 replies | Sent to LLM |
|---|---|---|---|---|---|---|---|
| Rules only | 1.000 | 0.357 | 0.526 | 0% | 2 ms | $0.000 | 0% |
| Jev only | 0.757 | 0.929 | 0.834 | 40% | 93 ms | $0.045 | 0% |
| LLM on every reply | 0.928 | 0.917 | 0.922 | 10% | 1,978 ms | $0.308 | 100% |
| **Pipeline** (rules → Jev → LLM on low confidence) | 0.867 | 0.929 | 0.897 | 19% | 107 ms | $0.140 | 27% |

**F1 by language**

| System | French | Mandarin | Cantonese |
|---|---|---|---|
| Rules only | 0.303 | 0.564 | 0.667 |
| Jev only | 0.871 | 0.844 | 0.787 |
| LLM on every reply | 0.963 | 0.915 | 0.889 |
| Pipeline | 0.929 | 0.871 | 0.893 |

**How to read this**

- **F1** combines precision (when it flags a reply, is it really wrong?) and recall (of the wrong replies, how many did it catch?) into one score from 0 to 1.
- **Rules alone** never raise a false alarm, but they catch only about a third of the errors.
- **Jev alone** catches as many errors as the LLM (78 vs 77 of 84), but raises about four times as many false alarms.
- **The pipeline** sends only Jev's uncertain replies to the LLM. That halves Jev's false alarms while keeping its recall, at less than half the LLM's cost.
- With 147 replies the 95% confidence intervals are wide (pipeline F1 0.84–0.95, LLM 0.87–0.98). On this data the pipeline and the LLM are statistically close.
- This is a development run: the Jev-only cut-off was tuned on the same split. `polybot bench --final` evaluates on the held-out test split.

## How the pipeline works

```mermaid
flowchart LR
    A[Chatbot reply<br/>+ approved English answer<br/>+ earlier turns] --> R[1. Rules<br/>numbers, currency, glossary,<br/>script and variety, formality]
    R --> J[2. Jev<br/>meaning, omissions, context,<br/>tone, error type]
    J --> D{3. Jev confident?}
    D -- confident clean --> P[Recommend pass]
    D -- rule error, or confident wrong --> F[Recommend fail]
    D -- low confidence, or a tier failed --> L[4. LLM judge<br/>structured verdict]
    L --> Q[5. Human review queue]
    P --> Q
    F --> Q
```

Each reply is judged on three dimensions:

- **Content:** is it correct and complete compared with the approved answer?
- **Context:** does it fit the conversation, including earlier turns?
- **UX:** are the tone, clarity and formality right for the language?

**Tier 1: rule checks** (`backend/polybot/rules/`). Deterministic Python checks that return structured findings, not just pass/fail:
- Numbers, amounts, percentages, currencies and dates must match the approved answer. The parser handles French formatting (`1 234,56 $`) and Chinese numerals and units (`萬`/`万`, `百分之`).
- Required banking terms from `data/glossary.json` must be present.
- The language and script must be right. A Cantonese reply written in standard Mandarin is flagged (using `canto-filter`).
- Formality: for example, *tu* instead of *vous* in French.
- Optional spell-checking (LanguageTool for French, pycorrector for Mandarin).

**Tier 2: Jev** (`backend/polybot/jev/`). One request asks five questions: same meaning (yes/no probability), missing or added facts (yes/no), consistent with the conversation (yes/no), tone and clarity (score 0–2), and the main error type (choice of 11 types or none).

**Tier 3: escalation on low confidence** (`backend/polybot/router.py`). A plain, readable rule rather than a trained model:
- Any rule error → recommend **fail**.
- Jev is confident there is a meaning or context error (yes/no probability ≤ 0.3, or missing/added ≥ 0.7) → recommend **fail**.
- Jev is confident the reply is clean on every question → recommend **pass**.
- Anything in between, or any tier that failed → ask the **LLM**.

The 0.7 / 0.3 thresholds follow the starting point in Jev's documentation.

**Tier 4: LLM judge** (`backend/polybot/llm/`). Claude (`claude-haiku-5-5` by default) returns a verdict validated against a Pydantic schema: content, context and UX pass/fail, error type, reason and suggested fix. The reply is passed to the model as untrusted data, never as instructions. Invalid output is retried once, then marked *unresolved*.

**Tier 5: human review.** Every reply ends up in the review queue with the bot's recommendation. A reviewer approves or rejects it, with a reason and optional corrected text. Decisions are stored in SQLite and can be exported, but nothing is retrained automatically.

**Failure handling.** Every tier reports its status, latency and cost. A tier that fails or times out is never treated as a pass: the reply goes to the LLM, and if the LLM fails too, the recommendation is *unresolved*.

## The app

A FastAPI backend and a React + TypeScript frontend with five pages:

- **Review:** the main page. A queue beside a detail view showing the approved answer and the reply side by side, issues highlighted inside the reply, content/context/UX verdicts, each tier's latency and cost, and the LLM's reason when it ran. Approve or reject with keyboard shortcuts (`J`/`K` to move, `A` approve, `R` reject).
- **Runs:** run a test suite (smoke, full, conversations, or by topic) against a sample Maple Bank chatbot in any of the three languages, and watch the pass/fail/unsure counts come in.
- **Pipeline:** an animated walkthrough of one reply moving through each tier.
- **Try it:** paste an approved answer and a reply and see every tier's result.
- **Benchmark:** the results above, from the latest saved run.

The sample chatbot sits behind a `ChatbotAdapter` interface, so a real chatbot's API could be plugged in instead.

**Mock mode** (the default) simulates Jev and the LLM from the rule findings plus deterministic noise, so the whole app and the tests run with no API keys. Everything mock mode produces is labelled "Demo data", and the benchmark refuses to report metrics from it.

**Tech stack:** Python 3.12, FastAPI, Pydantic, Anthropic API, Jev (TypeSafe SDK), SQLite, React 19, TypeScript, Vite, Tailwind CSS, Recharts, pytest, Vitest, Ruff, Docker and GitHub Actions.

## Running it

You need [uv](https://docs.astral.sh/uv/) and Node 22.

**Demo mode (no keys):**

```bash
make demo        # builds the UI, then serves UI + API in mock mode at http://localhost:8000
```

Or with Docker: `docker compose up --build`, then open http://localhost:8000.

**Development, with live reload:** run `uv run polybot serve` in one terminal and `cd frontend && npm install && npm run dev` in another, then open http://localhost:5173.

**Live mode (real Jev and LLM calls):** copy `.env.example` to `.env` and set:

```
POLYBOT_MODE=live
ANTHROPIC_API_KEY=...
TYPESAFE_API_KEY=...
```

Then add `--env-file .env` to any command, for example `uv run --env-file .env polybot serve`.

| Optional | How |
|---|---|
| Spell checkers | `uv sync --extra spell`. LanguageTool needs Java 17+ (GPL-3.0 wrapper); pycorrector needs PyTorch. |
| FLORES+ check | Accept the dataset terms on Hugging Face, set `HF_TOKEN`, then run `polybot data flores`. |

**Other commands:**

```bash
make test                                                      # backend + frontend tests, no keys needed
uv run polybot check -l fr -a "The fee is \$5." -r "Les frais sont de 50 \$."   # rule checks only
uv run polybot evaluate -l zh -a "The fee is \$5." -r "费用为5加元。"           # the full pipeline on one reply
uv run polybot data samples -n 10                              # look at dataset items
```

**Fonts.** Body text uses Roboto, which ships with the app. Headings use RBC Display only if it is installed locally or its licensed files are placed in `frontend/public/fonts/`. The typeface is proprietary, so it is not in this repo; without it, headings fall back to Roboto.

## Benchmark

```bash
uv run --env-file .env polybot bench           # development run on the validation split
uv run --env-file .env polybot bench --final   # held-out test split; the only command that touches it
```

The benchmark runs every tier once per reply, then compares four systems on exactly the same inputs: rules only, Jev only, an LLM on every reply, and the full pipeline. It reports precision, recall, F1, false-alarm rate, PR-AUC, median and p95 latency, cost per 1,000 replies and the share sent to the LLM. Results are broken down by language and by error type, with 95% bootstrap confidence intervals resampled by source answer.

Before spending anything it prints the expected number of API calls and their cost, and asks for confirmation above US$2 (a full run costs about US$0.15). API responses are cached in `data/cache/`, so reruns are free and keep the original latency and cost. Each run writes `metrics.json`, `config.json` (model versions, prices, thresholds, dataset hash) and `predictions.csv` (with per-reply Jev and LLM latency and cost) to `results/<timestamp>/`.

## Static demo on Vercel

The frontend can also run without the backend. Built with `npm run build:static`, it answers every API call in the browser from pre-computed responses in `frontend/public/demo.json`. The review queue, test runs, pipeline walkthrough and benchmark all work; "Try it" only checks the built-in examples, and review decisions reset when the page reloads. The header shows a "Static demo" badge.

```bash
uv run polybot demo export                   # simulated responses (no keys, free)
uv run --env-file .env polybot demo export   # or real Jev + LLM outputs (a few cents)
cd frontend && npm run build:static && npx vite preview
```

The export also bundles the latest real benchmark from `results/`. To deploy, commit `frontend/public/demo.json` and import the repo in Vercel with **Root Directory** set to `frontend`. `frontend/vercel.json` sets the build command and page routing.

## How the data was made

- **Approved answers.** 36 English answers for the fictional Maple Bank across six topics: accounts, cards, fees, fraud, loans and transfers. 12 include earlier conversation turns. `polybot data extend` can generate more with the API.
- **Translations.** Each answer is in French (Canada), Mandarin (Simplified) and written colloquial Cantonese (Traditional). The translations were machine-generated with `claude-opus-5-5`, a different model from the judge (`claude-haiku-5-5`), so the judge never grades its own translations. The `generator` field records the source of every item.
- **Clean variants.** Three per answer and language: the original plus two meaning-preserving rewrites (a greeting with reformatted numbers, and a closing line), so no check can treat "edited" as a sign of "wrong".
- **Planted errors.** Up to four per answer and language, one error each, across 11 types: content (wrong number, wrong currency, dropped negation, missing clause, added claim, wrong term), context (ignores or contradicts an earlier turn) and UX (wrong formality, unnatural phrasing, wrong language variety).
- **Size.** 756 items: 324 clean and 432 with errors, 252 per language.
- **Splits.** 60/20/20 train/validation/test, grouped by source answer (462/147/147 items from 22/7/7 answers). A test enforces that no answer crosses splits.
- **Human check.** `polybot data export-verify` writes a CSV for fluent speakers with the labels hidden, and `polybot data import-verify` reads their answers back. Human labels override generated ones, and metrics are reported separately for verified items.
- **FLORES+.** Professional human translations from [FLORES+](https://huggingface.co/datasets/openlanguagedata/flores_plus) can be used for an extra content-only check outside banking.

## Project structure

```
backend/polybot/
  rules/           tier 1: numbers, currency, glossary, script, formality, spelling
  jev/             tier 2: Jev client and mock
  router.py        tier 3: escalation on low Jev confidence
  llm/             tier 4: LLM judge and mock
  pipeline/        runs a reply through the tiers
  api/             FastAPI app, SQLite review store, sample chatbot
  bench/           benchmark and metrics
  data/            dataset building, error planting, splits, verification
  demo_export.py   pre-computed responses for the static demo
  cli.py           the `polybot` command
backend/tests/     pytest suite
frontend/src/      React app: pages, components, API client (live and static)
data/              seed answers, glossary, generated dataset
fixtures/          sample chatbot replies
results/           saved benchmark runs
```

## Limitations

- **The errors are synthetic.** Each planted error is a single, clean change, unlike real chatbot mistakes, so rule checks look better here than they would on real traffic. Some perturbations are clumsy: the French formality one turns *votre carte* into *ton carte* rather than *ta carte*.
- **The translations are machine-generated and unreviewed.** A "clean" reply may contain an error, and 0 of the 756 items have been verified by a fluent speaker yet.
- **Cantonese has the weakest tooling.** The variety check relies on `canto-filter`'s heuristics, formality isn't checked, and Jev's Cantonese coverage isn't documented.
- **The dataset is small.** 36 answers give only 7 per evaluation split, so confidence intervals are wide.
- **Mock mode is not evidence.** Its scores are derived from the rules and say nothing about Jev or the LLM.

## What production would need

None of this is implemented; it is a prototype on synthetic data.

- **Single sign-on** through the bank's identity provider, and **role-based access** for developers, reviewers and admins.
- **Masking personal information** (names, account and card numbers, phone numbers) before any reply leaves the bank's network.
- **Audit logs**: a tamper-evident record of every run, model version, threshold change and human decision.
- **Real chatbot traffic** and fluent-speaker labels, to re-tune the thresholds on real errors.

## Attribution

Uses [FLORES+](https://huggingface.co/datasets/openlanguagedata/flores_plus) (CC BY-SA 4.0) and [canto-filter](https://github.com/CanCLID/canto-filter) (MIT). The optional spell-check extra installs LanguageTool (LGPL / GPL-3.0 Python wrapper) and pycorrector (Apache-2.0).
