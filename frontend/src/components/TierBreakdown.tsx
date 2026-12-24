import type { PipelineResult, TierResult } from "../api/types";
import { fmt, LANG_ATTR, LangText, Tag, VerdictBadge } from "./ui";

const TIER_LABEL: Record<string, string> = {
  rules: "1 · Rules",
  jev: "2 · Jev",
  llm: "4 · LLM judge",
};

function StatusText({ t }: { t: TierResult }) {
  const label = { ok: "Ran", skipped: "Skipped", failed: "Failed", timeout: "Timed out" }[t.status];
  const cls = t.status === "ok" ? "text-ink" : "font-medium text-fail";
  return <span className={cls}>{label}</span>;
}

function num(v: unknown, d = 3) {
  return typeof v === "number" ? v.toFixed(d) : "–";
}

export function TierTable({ result }: { result: PipelineResult }) {
  const ran = new Set(result.tiers.map((t) => t.tier));
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm tabular">
        <caption className="sr-only">Tiers that ran, with latency and cost</caption>
        <thead className="text-xs text-muted">
          <tr>
            <th className="py-1 pr-3 font-medium">Tier</th>
            <th className="py-1 pr-3 font-medium">Status</th>
            <th className="py-1 pr-3 text-right font-medium">Latency</th>
            <th className="py-1 text-right font-medium">Cost</th>
          </tr>
        </thead>
        <tbody>
          {result.tiers.map((t) => (
            <tr key={t.tier} className="border-t border-line/60">
              <td className="py-1.5 pr-3">{TIER_LABEL[t.tier] ?? t.tier}</td>
              <td className="py-1.5 pr-3">
                <StatusText t={t} />
                {t.error && <span className="ml-2 text-xs text-muted">{t.error}</span>}
              </td>
              <td className="py-1.5 pr-3 text-right">{fmt.ms(t.latency_ms)}</td>
              <td className="py-1.5 text-right">{fmt.usd(t.cost_usd)}</td>
            </tr>
          ))}
          <tr className="border-t border-line/60 text-muted">
            <td className="py-1.5 pr-3">3 · Jev confidence</td>
            <td className="py-1.5 pr-3" colSpan={3}>
              {result.route_reason} → {result.route === "llm" ? "sent to LLM" : `recommend ${result.route}`}
            </td>
          </tr>
          {!ran.has("llm") && (
            <tr className="border-t border-line/60 text-muted">
              <td className="py-1.5 pr-3">4 · LLM judge</td>
              <td className="py-1.5 pr-3" colSpan={3}>Not needed</td>
            </tr>
          )}
          <tr className="border-t border-line font-medium">
            <td className="py-1.5 pr-3">Total</td>
            <td />
            <td className="py-1.5 pr-3 text-right">{fmt.ms(result.latency_ms)}</td>
            <td className="py-1.5 text-right">{fmt.usd(result.cost_usd)}</td>
          </tr>
        </tbody>
      </table>
    </div>
  );
}

export function TierDetails({ result }: { result: PipelineResult }) {
  const by = Object.fromEntries(result.tiers.map((t) => [t.tier, t]));
  const rules = by.rules;
  const jev = by.jev;
  const llm = by.llm;
  const lang = result.input.language;
  return (
    <div className="space-y-4">
      <div>
        <h3 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-muted">Rule findings</h3>
        {!rules ? (
          <p className="text-muted">Did not run.</p>
        ) : rules.findings.length === 0 ? (
          <p className="text-muted">No findings.</p>
        ) : (
          <ul className="space-y-1.5">
            {rules.findings.map((f, i) => (
              <li key={i} className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
                <span
                  className={`w-14 shrink-0 text-xs font-semibold uppercase ${f.severity === "error" ? "text-fail" : f.severity === "warning" ? "text-warn" : "text-muted"}`}
                >
                  {f.severity}
                </span>
                <span>{f.message}</span>
                {f.error_type && <Tag>{fmt.errorType(f.error_type)}</Tag>}
                {(f.expected || f.found) && (
                  <span className="w-full pl-16 text-xs text-muted">
                    expected <span>{f.expected ?? "–"}</span> · found <span lang={LANG_ATTR[lang]}>{f.found ?? "–"}</span>
                  </span>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
      <div>
        <div>
          <h3 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-muted">Jev</h3>
          {jev?.status === "ok" ? (
            <dl className="grid grid-cols-2 gap-x-3 gap-y-0.5 tabular">
              <dt className="text-muted">Same meaning</dt>
              <dd>{num(jev.data.p_same_meaning, 2)}</dd>
              <dt className="text-muted">Missing / added</dt>
              <dd>{num(jev.data.p_missing_or_added, 2)}</dd>
              <dt className="text-muted">Fits conversation</dt>
              <dd>{num(jev.data.p_consistent_context, 2)}</dd>
              <dt className="text-muted">Tone (0–2)</dt>
              <dd>{num(jev.data.tone_score, 2)}</dd>
              <dt className="text-muted">Main error</dt>
              <dd>{fmt.errorType(String(jev.data.error_type))}</dd>
            </dl>
          ) : (
            <p className="text-muted">{jev ? jev.error ?? jev.status : "Did not run."}</p>
          )}
        </div>
      </div>
      {llm && (
        <div>
          <h3 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-muted">LLM judge</h3>
          {llm.status === "ok" ? (
            <div className="space-y-1.5">
              <p>{result.llm_reason}</p>
              {result.suggested_fix && (
                <div className="rounded-md bg-white/70 p-2 ring-1 ring-line">
                  <p className="mb-0.5 text-xs text-muted">Suggested fix</p>
                  <LangText lang={lang}>{result.suggested_fix}</LangText>
                </div>
              )}
            </div>
          ) : (
            <p className="flex items-center gap-2">
              <VerdictBadge value="unresolved" label="Unresolved" /> {llm.error}
            </p>
          )}
        </div>
      )}
    </div>
  );
}

