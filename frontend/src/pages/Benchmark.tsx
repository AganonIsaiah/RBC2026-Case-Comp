import { type ReactNode, useEffect, useState } from "react";
import { CartesianGrid, LabelList, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../api/client";
import type { BenchmarkResponse, Comparison, Language } from "../api/types";
import { ErrorNote, fmt, LANG_LABEL, Loading, Panel, Stat } from "../components/ui";

const ORDER = ["rules_only", "jev_only", "llm_all", "pipeline"];

const times = (v: number | null) => (v == null ? "–" : `${v.toFixed(1)}×`);
const signed = (v: number | null) => (v == null ? "–" : `${v >= 0 ? "+" : ""}${v.toFixed(3)}`);

/** Four equal tiles: short one-line labels, with the detail in each tile's hint line. */
function Headline({ title, c, fourth }: { title: string; c: Comparison; fourth: ReactNode }) {
  return (
    <Panel title={title}>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 [&>*]:h-full">
        <Stat label="Faster" value={times(c.speedup_median)} hint="median latency" />
        <Stat label="Cheaper" value={fmt.pct(c.cost_reduction, 0)} hint="cost per reply" />
        <Stat label="F1 vs LLM" value={signed(c.f1_difference)} hint="accuracy difference" />
        {fourth}
      </div>
    </Panel>
  );
}

function ci(v?: [number | null, number | null]) {
  if (!v || v[0] == null || v[1] == null) return "";
  return ` (${fmt.num(v[0], 2)}–${fmt.num(v[1], 2)})`;
}

export default function BenchmarkPage() {
  const [data, setData] = useState<BenchmarkResponse | null>(null);
  const [error, setError] = useState<unknown>(null);
  const load = () => {
    setError(null);
    api.benchmark().then(setData, setError);
  };
  useEffect(load, []);

  if (error) return <ErrorNote error={error} onRetry={load} />;
  if (!data) return <Loading label="Loading benchmark" />;
  if (!data.available || !data.metrics)
    return (
      <Panel title="Benchmark">
        <div className="mx-auto max-w-xl py-8 text-center">
          <p className="text-lg font-semibold tracking-tight">Not yet measured</p>
          <p className="mt-1 text-sm text-muted">
            Numbers here come only from live runs saved in <code className="font-mono text-ink-2">results/</code>. Mock runs never appear on this page.
          </p>
          <pre className="mx-auto mt-5 w-fit rounded-xl bg-ink px-4 py-3 text-left font-mono text-[12.5px] text-white/90">
            <span className="select-none text-white/40">$ </span>POLYBOT_MODE=live uv run polybot bench
          </pre>
          <p className="mt-2 text-xs text-muted">
            Add <code className="font-mono">--final</code> only for the last run: it is the one command that touches the test split.
          </p>
        </div>
      </Panel>
    );

  const m = data.metrics;
  const systems = ORDER.filter((k) => m.systems[k]);
  const chart = systems.map((k) => ({
    name: m.systems_labels[k],
    cost: m.systems[k].overall.cost_per_1000_usd ?? 0,
    recall: m.systems[k].overall.recall ?? 0,
  }));
  const langs = Object.keys(m.systems[systems[0]].by_language) as Language[];
  const th = "py-1.5 pr-3 text-right font-medium";
  const td = "py-1.5 pr-3 text-right";

  return (
    <div className="space-y-4">
      <Panel title={`Results · ${data.run}`}>
        <p className="text-sm text-muted">
          Split: <b>{m.split}</b>
          {m.final ? " (final)" : " (development run, thresholds tuned on this split)"} · {m.n_items} replies from {m.n_sources} source answers · human-verified:{" "}
          <b>{m.n_human_verified}</b>. Intervals are 95% bootstrap CIs resampled by source answer.
        </p>
      </Panel>
      <div className="grid gap-4 xl:grid-cols-2">
        <Headline
          title="Jev vs an LLM on every reply"
          c={m.headline.jev_vs_llm}
          fourth={
            <Stat
              label="Jev latency"
              value={fmt.ms(m.systems.jev_only?.overall.latency_median_ms)}
              hint={`LLM: ${fmt.ms(m.systems.llm_all?.overall.latency_median_ms)}`}
            />
          }
        />
        <Headline
          title="Pipeline vs an LLM on every reply"
          c={m.headline.pipeline_vs_llm}
          fourth={
            <Stat
              label="LLM calls avoided"
              value={fmt.pct(m.headline.pipeline_vs_llm.llm_calls_avoided, 0)}
              hint={`${fmt.pct(m.systems.pipeline?.overall.llm_fraction, 0)} sent to LLM`}
            />
          }
        />
      </div>
      <Panel title="System comparison">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[860px] text-sm tabular">
            <thead className="text-xs text-muted">
              <tr>
                <th className="py-1.5 pr-3 text-left font-medium">System</th>
                <th className={th}>Precision</th>
                <th className={th}>Recall</th>
                <th className={th}>F1</th>
                <th className={th}>False alarms</th>
                <th className={th}>PR-AUC</th>
                <th className={th}>Median / p95 latency</th>
                <th className={th}>Cost / 1k</th>
                <th className={th}>Sent to LLM</th>
              </tr>
            </thead>
            <tbody>
              {systems.map((k) => {
                const o = m.systems[k].overall;
                return (
                  <tr key={k} className="border-t border-line/60">
                    <td className="py-1.5 pr-3">{m.systems_labels[k]}</td>
                    <td className={td}>{fmt.num(o.precision, 3)}<span className="text-xs text-muted">{ci(o.ci95?.precision)}</span></td>
                    <td className={td}>{fmt.num(o.recall, 3)}<span className="text-xs text-muted">{ci(o.ci95?.recall)}</span></td>
                    <td className={td}>{fmt.num(o.f1, 3)}<span className="text-xs text-muted">{ci(o.ci95?.f1)}</span></td>
                    <td className={td}>{fmt.pct(o.false_alarm_rate)}</td>
                    <td className={td}>{fmt.num(o.pr_auc, 3)}</td>
                    <td className={td}>{fmt.ms(o.latency_median_ms)} / {fmt.ms(o.latency_p95_ms)}</td>
                    <td className={td}>{fmt.usd(o.cost_per_1000_usd)}</td>
                    <td className={td}>{fmt.pct(o.llm_fraction, 0)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Panel>
      <div className="grid gap-4 xl:grid-cols-2">
        <Panel title="Cost against recall">
          <div className="h-72" role="img" aria-label="Scatter chart of cost per 1,000 replies against recall for each system">
            <ResponsiveContainer>
              <ScatterChart margin={{ top: 10, right: 30, bottom: 30, left: 10 }}>
                <CartesianGrid stroke="#e4e7ec" />
                <XAxis type="number" dataKey="cost" name="Cost / 1k (USD)" label={{ value: "Cost per 1,000 replies (USD)", position: "insideBottom", offset: -15 }} />
                <YAxis type="number" dataKey="recall" name="Recall" domain={[0, 1]} label={{ value: "Recall", angle: -90, position: "insideLeft" }} />
                <Tooltip formatter={(v) => (typeof v === "number" ? v.toFixed(3) : String(v))} />
                <Scatter data={chart} fill="#4f46e5">
                  <LabelList dataKey="name" position="right" style={{ fontSize: 11 }} />
                </Scatter>
              </ScatterChart>
            </ResponsiveContainer>
          </div>
        </Panel>
        <Panel title="F1 by language">
          <div className="overflow-x-auto">
            <table className="w-full text-sm tabular">
              <thead className="text-xs text-muted">
                <tr>
                  <th className="py-1.5 pr-3 text-left font-medium">System</th>
                  {langs.map((l) => (
                    <th key={l} className={th}>{LANG_LABEL[l]}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {systems.map((k) => (
                  <tr key={k} className="border-t border-line/60">
                    <td className="py-1.5 pr-3">{m.systems_labels[k]}</td>
                    {langs.map((l) => (
                      <td key={l} className={td}>{fmt.num(m.systems[k].by_language[l]?.f1 ?? null, 3)}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      </div>
    </div>
  );
}
