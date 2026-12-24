/**
 * Static demo backend: answers every API call in the browser from pre-computed responses in
 * /demo.json (made by `polybot demo export`). Used when the app is built with `npm run build:static`,
 * so the site runs on Vercel with no server. Review decisions and test runs live in memory and
 * reset when the page reloads.
 */
import type {
  BenchmarkResponse,
  Counts,
  Decision,
  EvalInput,
  Language,
  Meta,
  PipelineResult,
  ReviewDetail,
  ReviewStatus,
  ReviewSummary,
  Run,
} from "./types";

export interface DemoData {
  generated_utc: string;
  mock: boolean;
  meta: Meta;
  suites: Record<string, string[]>;
  cases: Record<string, Partial<Record<Language, PipelineResult>>>;
  evaluations: { force_llm: boolean; result: PipelineResult }[];
  benchmark: BenchmarkResponse;
}

export class StaticApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

interface Stored {
  id: number;
  run_id: string | null;
  source_id: string | null;
  created_at: number;
  status: ReviewStatus;
  result: PipelineResult;
  decisions: Decision[];
}

interface StaticRun {
  id: string;
  created_at: number;
  suite: string;
  languages: Language[];
  items: { source_id: string; result: PipelineResult }[];
  stored: boolean;
  /** Pre-loaded runs are already complete; new runs play forward over time. */
  complete: boolean;
}

const MS_PER_REPLY = 120;
const LANGS: Language[] = ["fr", "zh", "yue"];

/** Same input, same answer: language, force flag and the exact texts. */
export function inputKey(inp: EvalInput, force: boolean): string {
  const turns = inp.conversation.map((t) => [t.role, t.text.trim()]);
  return JSON.stringify([inp.language, force, inp.approved_answer_en.trim(), inp.reply.trim(), turns]);
}

const emptyCounts = (): Counts => ({ pass: 0, fail: 0, unresolved: 0 });
const now = () => Date.now() / 1000;
const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));

export class StaticBackend {
  private evals: Stored[] = [];
  private runs: StaticRun[] = [];
  private lookup = new Map<string, PipelineResult>();
  private nextId = 1;
  private nextRun = 1;

  constructor(
    private data: DemoData,
    private clock: () => number = now,
  ) {
    for (const e of data.evaluations) this.lookup.set(inputKey(e.result.input, e.force_llm), e.result);
    for (const byLang of Object.values(data.cases))
      for (const r of Object.values(byLang)) if (r) this.lookup.set(inputKey(r.input, false), r);
    // Start with one finished run over the full suite, so the review queue is not empty.
    const created = Date.parse(data.generated_utc) / 1000 || this.clock();
    const first = this.makeRun(data.suites.full ? "full" : Object.keys(data.suites)[0], LANGS, created - 3600);
    first.complete = true;
    this.storeRun(first);
  }

  private makeRun(suite: string, languages: Language[], created: number): StaticRun {
    const items = (this.data.suites[suite] ?? []).flatMap((sid) =>
      languages.flatMap((l) => {
        const r = this.data.cases[sid]?.[l];
        return r ? [{ source_id: sid, result: r }] : [];
      }),
    );
    const run: StaticRun = { id: `demo-${this.nextRun++}`, created_at: created, suite, languages, items, stored: false, complete: false };
    this.runs.unshift(run);
    return run;
  }

  private storeRun(run: StaticRun) {
    if (run.stored) return;
    run.stored = true;
    run.items.forEach((it, i) => this.add(it.result, run.id, it.source_id, run.created_at + i * (MS_PER_REPLY / 1000)));
  }

  private add(result: PipelineResult, run_id: string | null, source_id: string | null, created_at = this.clock()): Stored {
    const s: Stored = { id: this.nextId++, run_id, source_id, created_at, status: "pending", result, decisions: [] };
    this.evals.push(s);
    return s;
  }

  private done(run: StaticRun): number {
    if (run.complete) return run.items.length;
    const n = Math.floor(((this.clock() - run.created_at) * 1000) / MS_PER_REPLY);
    return Math.max(0, Math.min(run.items.length, n));
  }

  private runView(run: StaticRun): Run {
    const done = this.done(run);
    const finished = done >= run.items.length;
    if (finished) this.storeRun(run);
    const counts = emptyCounts();
    const by_language = Object.fromEntries(run.languages.map((l) => [l, emptyCounts()])) as Record<string, Counts>;
    for (const it of run.items.slice(0, done)) {
      counts[it.result.recommendation] += 1;
      by_language[it.result.input.language][it.result.recommendation] += 1;
    }
    return {
      id: run.id,
      created_at: run.created_at,
      suite: run.suite,
      languages: run.languages,
      status: finished ? "finished" : "running",
      total: run.items.length,
      done,
      error: null,
      mock: this.data.mock,
      counts,
      by_language,
    };
  }

  private detail(s: Stored): ReviewDetail {
    return { id: s.id, run_id: s.run_id, status: s.status, result: s.result, decisions: s.decisions };
  }

  private find(id: number): Stored {
    const s = this.evals.find((e) => e.id === id);
    if (!s) throw new StaticApiError(404, "evaluation not found");
    return s;
  }

  meta(): Meta {
    return { ...this.data.meta, static: true };
  }

  async evaluate(input: EvalInput, store: boolean, force: boolean): Promise<PipelineResult> {
    const hit = this.lookup.get(inputKey(input, force));
    await wait(250);
    if (!hit)
      throw new StaticApiError(
        501,
        "This static demo can only check its built-in examples. Pick one of the example replies, or run PolyBot locally to check your own text.",
      );
    const result: PipelineResult = { ...hit };
    if (store) result.evaluation_id = this.add(hit, null, null).id;
    return result;
  }

  createRun(languages: Language[], suite: string): { id: string } {
    if (!this.data.suites[suite]) throw new StaticApiError(404, `unknown suite ${JSON.stringify(suite)}`);
    const langs = LANGS.filter((l) => languages.includes(l));
    return { id: this.makeRun(suite, langs, this.clock()).id };
  }

  run(id: string): Run {
    const r = this.runs.find((x) => x.id === id);
    if (!r) throw new StaticApiError(404, "run not found");
    return this.runView(r);
  }

  listRuns(): { runs: Run[] } {
    return { runs: this.runs.map((r) => this.runView(r)) };
  }

  reviews(f: Record<string, string | undefined>): { items: ReviewSummary[] } {
    const rank = { unresolved: 0, fail: 1, pass: 2 } as const;
    const items = this.evals
      .filter(
        (e) =>
          (!f.language || e.result.input.language === f.language) &&
          (!f.status || e.status === f.status) &&
          (!f.error_type || e.result.error_type === f.error_type) &&
          (!f.run_id || e.run_id === f.run_id) &&
          (!f.recommendation || e.result.recommendation === f.recommendation),
      )
      .sort((a, b) => rank[a.result.recommendation] - rank[b.result.recommendation] || b.id - a.id)
      .slice(0, 500)
      .map((e) => ({
        id: e.id,
        run_id: e.run_id,
        created_at: e.created_at,
        language: e.result.input.language,
        source_id: e.source_id,
        recommendation: e.result.recommendation,
        route: e.result.route,
        error_type: e.result.error_type,
        status: e.status,
        reply_preview: e.result.input.reply.slice(0, 140),
        mock: e.result.mock,
      }));
    return { items };
  }

  review(id: number): ReviewDetail {
    return this.detail(this.find(id));
  }

  decide(id: number, decision: "approve" | "reject", reason: string, corrected_text?: string): ReviewDetail {
    const s = this.find(id);
    if (decision === "reject" && !reason.trim()) throw new StaticApiError(422, "a reason is required to reject");
    s.decisions.push({
      id: s.decisions.length + 1,
      decision,
      reason: reason.trim(),
      corrected_text: corrected_text || null,
      reviewer: null,
      created_at: this.clock(),
    });
    s.status = decision === "approve" ? "approved" : "rejected";
    return this.detail(s);
  }

  benchmark(): BenchmarkResponse {
    return this.data.benchmark;
  }
}

let backend: Promise<StaticBackend> | null = null;

export function staticBackend(): Promise<StaticBackend> {
  backend ??= fetch(`${import.meta.env.BASE_URL}demo.json`)
    .then((r) => {
      if (!r.ok) throw new StaticApiError(r.status, "demo.json not found. Run `uv run polybot demo export`, then rebuild.");
      return r.json() as Promise<DemoData>;
    })
    .then((d) => new StaticBackend(d));
  return backend;
}
