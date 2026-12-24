import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import type { EvalInput, PipelineResult, TierResult } from "../api/types";
import { highlightSegments } from "../components/highlight";
import { Button, ErrorNote, fmt, LANG_LABEL, LangText, Panel, VerdictBadge } from "../components/ui";
import examples from "../demo/examples.json";

/** Illustrative samples. Each runs through the real pipeline (simulated tiers in mock mode). */
type Sample = { id: string; title: string; note: string; input: EvalInput };
export const SAMPLES = examples.pipeline_samples as Sample[];

type StageId = "rules" | "jev" | "route" | "llm" | "human";
type StageState = "waiting" | "active" | "done" | "skipped" | "problem";

interface Stage {
  id: StageId;
  step: string;
  name: string;
  what: string;
}

const STAGES: Stage[] = [
  { id: "rules", step: "1", name: "Rules", what: "Numbers, currency, glossary, script, formality" },
  { id: "jev", step: "2", name: "Jev", what: "Meaning, omissions, context fit, tone" },
  { id: "route", step: "3", name: "Jev confidence", what: "Auto-pass, auto-fail, or ask the LLM" },
  { id: "llm", step: "4", name: "LLM judge", what: "Only when Jev is unsure" },
  { id: "human", step: "5", name: "Human review", what: "A reviewer makes the final call" },
];

const STEP_MS = 550;

function prefersReducedMotion() {
  return typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
}

function n(v: unknown, d = 2) {
  return typeof v === "number" ? v.toFixed(d) : "–";
}

function Meter({ value, label }: { value: number; label: string }) {
  return (
    <div>
      <div className="flex justify-between text-xs text-muted">
        <span>{label}</span>
        <span className="tabular text-ink">{fmt.pct(value, 0)}</span>
      </div>
      <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-accent/10" role="presentation">
        <div className="h-full rounded-full bg-accent transition-[width] duration-700" style={{ width: `${Math.round(value * 100)}%` }} />
      </div>
    </div>
  );
}

function tierBody(t: TierResult | undefined, id: StageId) {
  if (!t) return null;
  if (t.status !== "ok") return <p className="text-sm font-medium text-fail">{t.error ?? t.status}</p>;
  if (id === "rules") {
    const errors = t.findings.filter((f) => f.severity === "error");
    const warnings = t.findings.filter((f) => f.severity === "warning");
    if (!errors.length && !warnings.length) return <p className="text-sm">No problems found.</p>;
    const first = errors[0] ?? warnings[0];
    return (
      <div className="space-y-1 text-sm">
        <p className="font-medium">
          {errors.length} error{errors.length === 1 ? "" : "s"}, {warnings.length} warning{warnings.length === 1 ? "" : "s"}
        </p>
        <p className="text-muted">{first.message}</p>
      </div>
    );
  }
  if (id === "jev")
    return (
      <div className="space-y-2">
        {typeof t.data.p_same_meaning === "number" && <Meter value={t.data.p_same_meaning} label="Same meaning" />}
        {typeof t.data.p_consistent_context === "number" && <Meter value={t.data.p_consistent_context} label="Fits conversation" />}
        <p className="text-xs text-muted">Tone {n(t.data.tone_score)} / 2</p>
      </div>
    );
  return null;
}

const STATE_STYLE: Record<StageState, string> = {
  waiting: "opacity-45",
  active: "ring-2 ring-accent/60 shadow-lg shadow-accent/15",
  done: "",
  skipped: "opacity-60",
  problem: "ring-2 ring-fail-line",
};

function StageCard({ stage, state, children, footer }: { stage: Stage; state: StageState; children?: React.ReactNode; footer?: React.ReactNode }) {
  const badge =
    state === "waiting" ? "Waiting" : state === "active" ? "Running" : state === "skipped" ? "Not needed" : state === "problem" ? "Failed" : "Done";
  return (
    <li
      aria-current={state === "active" ? "step" : undefined}
      className={`glass relative flex min-h-[11rem] flex-col rounded-2xl p-4 transition-all duration-300 ${STATE_STYLE[state]}`}
    >
      <div className="flex items-start justify-between gap-2">
        <span
          className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-sm font-bold ${state === "done" || state === "active" ? "bg-accent text-white" : "bg-white text-muted ring-1 ring-line"}`}
        >
          {stage.step}
        </span>
        <span className={`text-xs font-medium ${state === "problem" ? "text-fail" : "text-muted"}`}>{badge}</span>
      </div>
      <h3 className="mt-2 text-base font-bold text-navy">{stage.name}</h3>
      <p className="text-xs text-muted">{stage.what}</p>
      <div className="mt-3 flex-1">{state === "waiting" || state === "active" ? null : children}</div>
      {footer && state !== "waiting" && state !== "active" && <div className="mt-3 border-t border-line/70 pt-2 text-xs text-muted tabular">{footer}</div>}
    </li>
  );
}

function Connector({ lit }: { lit: boolean }) {
  return (
    <li aria-hidden="true" className="hidden items-center xl:flex">
      <div className={`h-0.5 w-full rounded-full transition-colors duration-300 ${lit ? "bg-accent" : "bg-line"}`} />
    </li>
  );
}

export default function PipelinePage() {
  const [params] = useSearchParams();
  const linked = SAMPLES.find((s) => s.id === params.get("sample"));
  const [sampleId, setSampleId] = useState(linked?.id ?? SAMPLES[0].id);
  const [forceLlm, setForceLlm] = useState(false);
  const [result, setResult] = useState<PipelineResult | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [shown, setShown] = useState(-1); // index of the last revealed stage
  const timer = useRef<number | undefined>(undefined);
  const sample = SAMPLES.find((s) => s.id === sampleId)!;

  useEffect(() => () => window.clearInterval(timer.current), []);

  // A link like /pipeline?sample=number opens that sample and runs it.
  useEffect(() => {
    if (linked) run();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const run = async () => {
    window.clearInterval(timer.current);
    setBusy(true);
    setError(null);
    setResult(null);
    setShown(-1);
    try {
      const r = await api.evaluate(sample.input, false, forceLlm);
      setResult(r);
      if (prefersReducedMotion()) {
        setShown(STAGES.length);
      } else {
        setShown(0);
        timer.current = window.setInterval(() => {
          setShown((s) => {
            if (s >= STAGES.length) window.clearInterval(timer.current);
            return Math.min(s + 1, STAGES.length);
          });
        }, STEP_MS);
      }
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  const by = Object.fromEntries((result?.tiers ?? []).map((t) => [t.tier, t])) as Record<string, TierResult>;
  const llmRan = Boolean(by.llm);

  const stateOf = (i: number): StageState => {
    if (!result || i > shown) return "waiting";
    if (i === shown) return "active";
    const id = STAGES[i].id;
    if (id === "llm" && !llmRan) return "skipped";
    const t = by[id];
    if (t && t.status !== "ok") return "problem";
    return "done";
  };

  const finished = result != null && shown >= STAGES.length;

  return (
    <div className="space-y-4">
      <Panel title="How one reply moves through the pipeline">
        <div className="space-y-4">
          <p className="max-w-3xl text-sm text-muted">
            Pick a sample and run it. Cheap checks run first; the paid LLM is only called when Jev is unsure. A human always makes the
            final decision.
          </p>
          <div role="radiogroup" aria-label="Sample reply" className="grid gap-2 sm:grid-cols-2 xl:grid-cols-4">
            {SAMPLES.map((s) => (
              <button
                key={s.id}
                role="radio"
                aria-checked={s.id === sampleId}
                onClick={() => {
                  setSampleId(s.id);
                  setResult(null);
                  setShown(-1);
                }}
                className={`rounded-xl p-3 text-left ring-1 ring-inset transition-colors ${s.id === sampleId ? "bg-white ring-2 ring-accent/60" : "bg-white/50 ring-line hover:bg-white/80"}`}
              >
                <span className="flex items-center justify-between">
                  <span className="font-display font-bold text-navy">{s.title}</span>
                  <span className="text-xs text-muted">{LANG_LABEL[s.input.language]}</span>
                </span>
                <span className="mt-1 block text-xs text-muted">{s.note}</span>
              </button>
            ))}
          </div>
          <div className="grid gap-3 lg:grid-cols-2">
            <div className="inset rounded-xl px-4 py-3">
              <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted">Approved answer (English)</h3>
              <p lang="en" className="leading-relaxed">
                {sample.input.approved_answer_en}
              </p>
            </div>
            <div className="rounded-xl bg-white px-4 py-3 ring-1 ring-accent/25">
              <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted">Bot reply ({LANG_LABEL[sample.input.language]})</h3>
              {sample.input.conversation.length > 0 && (
                <ol className="mb-2 space-y-0.5 border-b border-line/70 pb-2 text-sm text-muted">
                  {sample.input.conversation.map((t, i) => (
                    <li key={i}>
                      <span className="text-xs font-medium">{t.role === "user" ? "Customer" : "Bot"}: </span>
                      <LangText lang={sample.input.language} className="inline">
                        {t.text}
                      </LangText>
                    </li>
                  ))}
                </ol>
              )}
              <LangText lang={sample.input.language}>
                {finished && result
                  ? highlightSegments(sample.input.reply, by.rules?.findings ?? []).map((seg, i) =>
                      seg.severity ? (
                        <mark key={i} className={`hl-${seg.severity}`} title={seg.message}>
                          {seg.text}
                        </mark>
                      ) : (
                        <span key={i}>{seg.text}</span>
                      ),
                    )
                  : sample.input.reply}
              </LangText>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-4">
            <Button variant="primary" onClick={run} disabled={busy}>
              {busy ? "Running…" : result ? "Run again" : "Run pipeline"}
            </Button>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={forceLlm} onChange={(e) => setForceLlm(e.target.checked)} className="accent-[var(--color-accent)]" />
              Always call the LLM judge
            </label>
          </div>
        </div>
      </Panel>

      {error ? <ErrorNote error={error} onRetry={run} /> : null}

      <ol aria-label="Pipeline stages" className="grid gap-3 sm:grid-cols-2 xl:grid-cols-[1fr_1.25rem_1fr_1.25rem_1fr_1.25rem_1fr_1.25rem_1fr] xl:gap-0">
        {STAGES.map((stage, i) => {
          const state = stateOf(i);
          const t = by[stage.id];
          let body: React.ReactNode = tierBody(t, stage.id);
          let footer: React.ReactNode = t ? `${fmt.ms(t.latency_ms)} · ${fmt.usd(t.cost_usd)}` : null;
          if (stage.id === "route" && result) {
            body = (
              <div className="space-y-2">
                <p className="text-sm font-medium">
                  {result.route === "llm" ? "Unsure → ask the LLM" : result.route === "pass" ? "Confident → auto-pass" : "Confident → auto-fail"}
                </p>
                <p className="text-xs text-muted">{result.route_reason}</p>
              </div>
            );
            footer = "Jev thresholds: ≥ 0.7 confident yes, ≤ 0.3 confident no";
          }
          if (stage.id === "llm") {
            if (!llmRan) {
              body = <p className="text-sm text-muted">Skipped: Jev was confident, so no paid call was made.</p>;
              footer = "$0";
            } else if (t?.status === "ok" && result) {
              body = (
                <div className="space-y-1.5 text-sm">
                  <div className="flex flex-wrap gap-1">
                    {(["content", "context", "ux"] as const).map((d) => (
                      <VerdictBadge key={d} value={result.dimensions[d] ?? "unknown"} label={`${d === "ux" ? "UX" : d[0].toUpperCase() + d.slice(1)}`} />
                    ))}
                  </div>
                  {result.llm_reason && <p className="line-clamp-4 text-muted">{result.llm_reason}</p>}
                </div>
              );
            }
          }
          if (stage.id === "human" && result) {
            body = (
              <div className="space-y-2 text-sm">
                <div className="flex items-center gap-2">
                  <span className="text-muted">Recommendation</span>
                  <VerdictBadge value={result.recommendation} />
                </div>
                {result.error_type !== "none" && <p className="text-muted">Likely error: {fmt.errorType(result.error_type)}</p>}
                <p className="text-xs text-muted">Waits in the review queue for approve or reject.</p>
              </div>
            );
            footer = null;
          }
          return (
            <PipelineCell key={stage.id} last={i === STAGES.length - 1} lit={state !== "waiting" && i < shown}>
              <StageCard stage={stage} state={state} footer={footer}>
                {body}
              </StageCard>
            </PipelineCell>
          );
        })}
      </ol>

      {finished && result && (
        <Panel>
          <div className="flex flex-wrap items-center gap-x-8 gap-y-2 text-sm" aria-live="polite">
            <span className="flex items-center gap-2">
              <span className="text-muted">Result</span> <VerdictBadge value={result.recommendation} />
            </span>
            <span>
              <span className="text-muted">Total latency</span> <span className="tabular font-medium">{fmt.ms(result.latency_ms)}</span>
            </span>
            <span>
              <span className="text-muted">Total cost</span> <span className="tabular font-medium">{fmt.usd(result.cost_usd)}</span>
            </span>
            <span>
              <span className="text-muted">LLM called</span> <span className="font-medium">{llmRan ? "Yes" : "No"}</span>
            </span>
            {result.mock && (
              <span className="text-xs text-muted">
                Demo data: Jev and the LLM are simulated from the rule findings, so a context error the rules can't see may pass here.
              </span>
            )}
          </div>
        </Panel>
      )}
    </div>
  );
}

/** A stage plus the connector after it, flattened into the parent grid. */
function PipelineCell({ children, last, lit }: { children: React.ReactNode; last: boolean; lit: boolean }) {
  return (
    <>
      {children}
      {!last && <Connector lit={lit} />}
    </>
  );
}
