export type Language = "fr" | "zh" | "yue";
export type Recommendation = "pass" | "fail" | "unresolved";
export type Verdict = "pass" | "fail" | "unknown";
export type ReviewStatus = "pending" | "approved" | "rejected";

export interface Turn {
  role: "user" | "assistant";
  text: string;
}

export interface EvalInput {
  language: Language;
  conversation: Turn[];
  approved_answer_en: string;
  reply: string;
}

export interface Finding {
  check: string;
  severity: "info" | "warning" | "error";
  message: string;
  error_type: string | null;
  dimension: string | null;
  expected: string | null;
  found: string | null;
  span?: [number, number] | null;
}

export interface TierResult {
  tier: string;
  status: "ok" | "skipped" | "failed" | "timeout";
  latency_ms: number;
  cost_usd: number;
  findings: Finding[];
  data: Record<string, unknown>;
  error: string | null;
}

export interface PipelineResult {
  input: EvalInput;
  tiers: TierResult[];
  route: "pass" | "fail" | "llm";
  route_reason: string;
  recommendation: Recommendation;
  dimensions: Record<string, Verdict>;
  error_type: string;
  llm_reason: string | null;
  suggested_fix: string | null;
  latency_ms: number;
  cost_usd: number;
  mock: boolean;
  evaluation_id?: number;
}

export interface Meta {
  mode: "mock" | "live";
  demo_data: boolean;
  /** True in the static Vercel build: responses are pre-computed, no backend. */
  static?: boolean;
  llm_model: string;
  jev_model: string;
  suites: Record<string, number>;
  chatbot: string;
}

export interface Counts {
  pass: number;
  fail: number;
  unresolved: number;
}

export interface Run {
  id: string;
  created_at: number;
  suite: string;
  languages: Language[];
  status: "running" | "finished" | "failed";
  total: number;
  done: number;
  error: string | null;
  mock: boolean;
  counts: Counts;
  by_language: Record<string, Counts>;
}

export interface ReviewSummary {
  id: number;
  run_id: string | null;
  created_at: number;
  language: Language;
  source_id: string | null;
  recommendation: Recommendation;
  route: string;
  error_type: string;
  status: ReviewStatus;
  reply_preview: string;
  mock: boolean;
}

export interface Decision {
  id: number;
  decision: "approve" | "reject";
  reason: string;
  corrected_text: string | null;
  reviewer: string | null;
  created_at: number;
}

export interface ReviewDetail {
  id: number;
  run_id: string | null;
  status: ReviewStatus;
  result: PipelineResult;
  decisions: Decision[];
}

export interface SystemMetrics {
  n: number;
  precision: number | null;
  recall: number | null;
  f1: number | null;
  false_alarm_rate: number | null;
  pr_auc: number | null;
  latency_median_ms: number | null;
  latency_p95_ms: number | null;
  cost_per_1000_usd: number | null;
  llm_fraction: number;
  ci95: Record<string, [number | null, number | null]>;
}

export interface Comparison {
  speedup_median: number | null;
  cost_reduction: number | null;
  f1_difference: number | null;
}

export interface BenchmarkResponse {
  available: boolean;
  message?: string;
  run?: string;
  config?: Record<string, unknown>;
  metrics?: {
    split: string;
    final: boolean;
    n_items: number;
    n_sources: number;
    n_human_verified: number;
    systems_labels: Record<string, string>;
    systems: Record<
      string,
      {
        overall: SystemMetrics;
        by_language: Record<string, Partial<SystemMetrics>>;
        by_error_type: Record<string, { n: number; flag_rate: number; metric: string }>;
      }
    >;
    headline: {
      jev_vs_llm: Comparison;
      pipeline_vs_llm: Comparison & { llm_calls_avoided: number };
    };
  };
}
