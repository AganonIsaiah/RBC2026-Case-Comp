import type { ReactNode } from "react";
import type { Finding, PipelineResult, TierResult } from "../api/types";
import { approvedSegments, highlightSegments, type Segment } from "./highlight";
import { TierDetails, TierTable } from "./TierBreakdown";
import { fmt, kindOf, LANG_ATTR, LANG_LABEL, LangText, Mono, Section, TEXT_TONE, VerdictIcon } from "./ui";

const tiersOf = (r: PipelineResult) => Object.fromEntries(r.tiers.map((t) => [t.tier, t])) as Record<string, TierResult | undefined>;

const SEV_ORDER = { error: 0, warning: 1, info: 2 } as const;
export const issuesOf = (r: PipelineResult): Finding[] =>
  (tiersOf(r).rules?.findings ?? []).filter((f) => f.severity !== "info").sort((a, b) => SEV_ORDER[a.severity] - SEV_ORDER[b.severity]);

/** The one sentence a reviewer should read first. */
export function headline(r: PipelineResult): string {
  const t = tiersOf(r);
  const firstError = issuesOf(r).find((f) => f.severity === "error");
  if (t.llm && t.llm.status !== "ok") return `LLM judge failed (${t.llm.error ?? t.llm.status}). Needs a human decision.`;
  if (r.recommendation === "fail" && r.llm_reason) return r.llm_reason;
  if (firstError) return firstError.message;
  if (r.llm_reason) return r.llm_reason;
  const warn = issuesOf(r)[0];
  if (r.recommendation === "pass") return warn ? `Passed with a warning: ${warn.message}` : "No problems found by any tier.";
  return warn?.message ?? r.route_reason;
}

function routeText(r: PipelineResult) {
  if (r.route === "llm") return "Sent to LLM: Jev confidence low";
  return `Auto-${r.route} on Jev confidence`;
}

/** Verdict, headline and decision actions: everything needed to decide, in one block. */
export function VerdictHeader({ result, meta, actions }: { result: PipelineResult; meta?: ReactNode; actions?: ReactNode }) {
  const kind = kindOf(result.recommendation);
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 flex-1 items-start gap-3">
          <span className={`mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-xl ring-1 ring-inset ${{ pass: "bg-pass-soft ring-pass-line", fail: "bg-fail-soft ring-fail-line", unknown: "bg-warn-soft ring-warn-line" }[kind]} ${TEXT_TONE[kind]}`}>
            <VerdictIcon kind={kind} className="h-5 w-5" />
          </span>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <span className={`text-lg font-semibold tracking-tight ${TEXT_TONE[kind]}`}>
                {result.recommendation === "unresolved" ? "Unsure" : result.recommendation === "pass" ? "Pass" : "Fail"}
              </span>
              {result.error_type !== "none" && <span className="text-lg font-semibold tracking-tight text-ink">· {fmt.errorType(result.error_type)}</span>}
            </div>
            <p className="mt-0.5 text-[15px] leading-snug text-ink-2">{headline(result)}</p>
          </div>
        </div>
        {actions}
      </div>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs text-muted">
        {meta}
        {(["content", "context", "ux"] as const).map((d) => {
          const v = result.dimensions[d] ?? "unknown";
          const k = kindOf(v);
          return (
            <span key={d} className="inline-flex items-center gap-1">
              {d === "ux" ? "UX" : d[0].toUpperCase() + d.slice(1)}
              <span className={`inline-flex items-center gap-0.5 font-medium ${v === "unknown" ? "text-faint" : TEXT_TONE[k]}`}>
                <VerdictIcon kind={k} className="h-3 w-3" />
                {v === "unknown" ? "n/a" : v}
              </span>
            </span>
          );
        })}
        <span>{routeText(result)}</span>
      </div>
    </div>
  );
}

export function Marks({ segments }: { segments: Segment[] }) {
  return (
    <>
      {segments.map((s, i) =>
        s.severity ? (
          <mark key={i} className={`hl-${s.severity}`} title={s.message}>
            {s.text}
          </mark>
        ) : (
          <span key={i}>{s.text}</span>
        ),
      )}
    </>
  );
}

/** Earlier turns, approved answer and reply, side by side, with issues marked in the reply. */
export function CompareTexts({ result }: { result: PipelineResult }) {
  const { input } = result;
  return (
    <div className="space-y-3">
      {input.conversation.length > 0 && (
        <div className="inset rounded-xl px-4 py-3">
          <h3 className="label mb-2">Earlier turns</h3>
          <ol className="space-y-1.5">
            {input.conversation.map((t, i) => (
              <li key={i} className="flex gap-2 text-[13.5px]">
                <span className="w-16 shrink-0 text-xs font-medium text-muted">{t.role === "user" ? "Customer" : "Bot"}</span>
                <span lang={LANG_ATTR[input.language]} className="text-ink-2">
                  {t.text}
                </span>
              </li>
            ))}
          </ol>
        </div>
      )}
      <div className="grid gap-3 lg:grid-cols-2">
        <div className="inset rounded-xl px-4 py-3">
          <h3 className="label mb-1.5">Approved answer · English</h3>
          <p lang="en" className="text-[15px] leading-relaxed text-ink-2">
            <Marks segments={approvedSegments(input.approved_answer_en, tiersOf(result).rules?.findings ?? [])} />
          </p>
        </div>
        <div className="rounded-xl bg-white px-4 py-3 ring-1 ring-accent/25">
          <h3 className="label mb-1.5">Bot reply · {LANG_LABEL[input.language]}</h3>
          <LangText lang={input.language} className="text-[15px]">
            <Marks segments={highlightSegments(input.reply, tiersOf(result).rules?.findings ?? [])} />
          </LangText>
        </div>
      </div>
    </div>
  );
}

/** Rule findings, worst first, with expected vs found. */
export function IssueList({ result }: { result: PipelineResult }) {
  const issues = issuesOf(result);
  const rules = tiersOf(result).rules;
  const lang = result.input.language;
  return (
    <Section label="Issues" aside={issues.length ? `${issues.length} from rules` : undefined}>
      {!rules || rules.status !== "ok" ? (
        <p className="text-sm text-fail">Rule checks did not run{rules?.error ? `: ${rules.error}` : "."}</p>
      ) : issues.length === 0 ? (
        <p className="text-sm text-muted">Rules found nothing. {result.route === "llm" ? "Meaning and context were left to the later tiers." : ""}</p>
      ) : (
        <ul className="divide-y divide-ink/5">
          {issues.map((f, i) => (
            <li key={i} className="flex gap-3 py-2 first:pt-0">
              <span
                className={`mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full ${f.severity === "error" ? "bg-fail-soft text-fail" : "bg-warn-soft text-warn"}`}
                title={f.severity}
              >
                <VerdictIcon kind={f.severity === "error" ? "fail" : "unknown"} className="h-3 w-3" />
              </span>
              <div className="min-w-0 flex-1">
                <p className="text-sm text-ink">{f.message}</p>
                {(f.expected || f.found) && (
                  <p className="mt-0.5 flex flex-wrap items-center gap-1.5 text-xs text-muted">
                    <span>expected</span>
                    <Mono className="rounded bg-pass-soft px-1 text-pass">{f.expected ?? "–"}</Mono>
                    {f.found ? (
                      <>
                        <span>found</span>
                        <Mono className="rounded bg-fail-soft px-1 text-fail">
                          <span lang={LANG_ATTR[lang]}>{f.found}</span>
                        </Mono>
                      </>
                    ) : (
                      <span>· not in reply</span>
                    )}
                  </p>
                )}
              </div>
              <Mono className="shrink-0 text-[11px] text-faint">{f.check}</Mono>
            </li>
          ))}
        </ul>
      )}
      {result.suggested_fix && (
        <div className="mt-3 rounded-xl bg-pass-soft/60 px-4 py-3 ring-1 ring-inset ring-pass-line">
          <h4 className="label mb-1 text-pass">Suggested fix</h4>
          <LangText lang={lang}>{result.suggested_fix}</LangText>
        </div>
      )}
    </Section>
  );
}

function Signal({ step, name, value, sub, problem }: { step: string; name: string; value: ReactNode; sub?: ReactNode; problem?: boolean }) {
  return (
    <div className="inset min-w-0 rounded-xl px-3 py-2.5">
      <div className="flex items-center gap-1.5 text-[11px] text-muted">
        <Mono className="text-[10.5px] text-faint">{step}</Mono>
        {name}
      </div>
      <div className={`mt-0.5 truncate text-[15px] font-semibold tracking-tight ${problem ? "text-fail" : "text-ink"}`}>{value}</div>
      {sub && <div className="truncate text-[11px] text-muted">{sub}</div>}
    </div>
  );
}

const pct = (v: unknown) => (typeof v === "number" ? fmt.pct(v, 0) : "–");

/** One tile per tier with its headline signal. */
export function SignalStrip({ result }: { result: PipelineResult }) {
  const t = tiersOf(result);
  const failed = (x?: TierResult) => x != null && x.status !== "ok";
  const rules = t.rules;
  const errs = rules?.findings.filter((f) => f.severity === "error").length ?? 0;
  const warns = rules?.findings.filter((f) => f.severity === "warning").length ?? 0;
  return (
    <Section
      label="Signals"
      aside={
        <span>
          <Mono>{fmt.ms(result.latency_ms)}</Mono> · <Mono>{fmt.usd(result.cost_usd)}</Mono>
        </span>
      }
    >
      <div className="grid grid-cols-2 gap-2 lg:grid-cols-4">
        <Signal
          step="1"
          name="Rules"
          problem={failed(rules)}
          value={failed(rules) ? "Failed" : errs ? `${errs} error${errs > 1 ? "s" : ""}` : warns ? `${warns} warning${warns > 1 ? "s" : ""}` : "Clean"}
          sub={errs && warns ? `+${warns} warning${warns > 1 ? "s" : ""}` : "numbers · terms · script"}
        />
        <Signal
          step="2"
          name="Jev"
          problem={failed(t.jev)}
          value={failed(t.jev) ? "Failed" : pct(t.jev?.data.p_same_meaning)}
          sub={t.jev?.status === "ok" ? `same meaning · fit ${pct(t.jev.data.p_consistent_context)}` : undefined}
        />
        <Signal step="3" name="Confidence" value={result.route === "llm" ? "Low" : "High"} sub={result.route === "llm" ? "→ LLM" : `→ auto-${result.route}`} />
        <Signal
          step="4"
          name="LLM judge"
          problem={failed(t.llm)}
          value={!t.llm ? "Skipped" : failed(t.llm) ? "Failed" : result.recommendation === "fail" ? "Fail" : "Pass"}
          sub={t.llm ? `${fmt.ms(t.llm.latency_ms)} · ${fmt.usd(t.llm.cost_usd)}` : "not needed · $0"}
        />
      </div>
    </Section>
  );
}

/** Full tier output, collapsed by default. */
export function RawTiers({ result }: { result: PipelineResult }) {
  return (
    <details className="group">
      <summary className="label flex cursor-pointer list-none items-center gap-1.5 hover:text-ink">
        <svg aria-hidden="true" viewBox="0 0 16 16" className="h-3 w-3 transition-transform group-open:rotate-90">
          <path d="M6 4l4 4-4 4" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
        </svg>
        Raw tier output
      </summary>
      <div className="mt-3 grid gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,340px)]">
        <TierDetails result={result} />
        <div className="space-y-1.5">
          <TierTable result={result} />
          <p className="text-xs text-muted">{result.route_reason}</p>
        </div>
      </div>
    </details>
  );
}
