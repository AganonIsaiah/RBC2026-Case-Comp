import type {
  BenchmarkResponse,
  EvalInput,
  Language,
  Meta,
  PipelineResult,
  ReviewDetail,
  ReviewSummary,
  Run,
} from "./types";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail ?? body);
    } catch {
      /* keep statusText */
    }
    throw new ApiError(res.status, detail);
  }
  return (await res.json()) as T;
}

export interface ReviewFilters {
  language?: Language | "";
  status?: string;
  error_type?: string;
  recommendation?: string;
  run_id?: string;
}

const liveApi = {
  meta: () => request<Meta>("/api/meta"),
  evaluate: (input: EvalInput, store = false, force_llm = false) =>
    request<PipelineResult>("/api/evaluate", { method: "POST", body: JSON.stringify({ ...input, store, force_llm }) }),
  createRun: (languages: Language[], suite: string) =>
    request<{ id: string }>("/api/runs", { method: "POST", body: JSON.stringify({ languages, suite }) }),
  run: (id: string) => request<Run>(`/api/runs/${id}`),
  runs: () => request<{ runs: Run[] }>("/api/runs"),
  reviews: (filters: ReviewFilters) => {
    const q = new URLSearchParams();
    Object.entries(filters).forEach(([k, v]) => v && q.set(k, v));
    return request<{ items: ReviewSummary[] }>(`/api/reviews?${q.toString()}`);
  },
  review: (id: number) => request<ReviewDetail>(`/api/reviews/${id}`),
  decide: (id: number, decision: "approve" | "reject", reason: string, corrected_text?: string) =>
    request<ReviewDetail>(`/api/reviews/${id}/decision`, {
      method: "POST",
      body: JSON.stringify({ decision, reason, corrected_text: corrected_text || null }),
    }),
  benchmark: () => request<BenchmarkResponse>("/api/benchmark/latest"),
};

/** Built with `npm run build:static`: every call is answered in the browser from demo.json. */
export const STATIC_DEMO = import.meta.env.VITE_STATIC_DEMO === "1";

function viaStatic<T>(fn: (b: import("./static").StaticBackend) => T | Promise<T>): Promise<T> {
  return import("./static")
    .then((m) => m.staticBackend())
    .then(fn)
    .catch((e: unknown) => {
      const status = (e as { status?: unknown } | null)?.status;
      if (e instanceof Error && typeof status === "number") throw new ApiError(status, e.message);
      throw e;
    });
}

const staticApi: typeof liveApi = {
  meta: () => viaStatic((b) => b.meta()),
  evaluate: (input, store = false, force_llm = false) => viaStatic((b) => b.evaluate(input, store, force_llm)),
  createRun: (languages, suite) => viaStatic((b) => b.createRun(languages, suite)),
  run: (id) => viaStatic((b) => b.run(id)),
  runs: () => viaStatic((b) => b.listRuns()),
  reviews: (filters) => viaStatic((b) => b.reviews(filters as Record<string, string | undefined>)),
  review: (id) => viaStatic((b) => b.review(id)),
  decide: (id, decision, reason, corrected_text) => viaStatic((b) => b.decide(id, decision, reason, corrected_text)),
  benchmark: () => viaStatic((b) => b.benchmark()),
};

export const api = STATIC_DEMO ? staticApi : liveApi;
