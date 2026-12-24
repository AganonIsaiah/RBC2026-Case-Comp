import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { Counts, Language, Run } from "../api/types";
import { useMeta } from "../App";
import { Button, Chip, Empty, ErrorNote, LANG_LABEL, LangCode, Loading, Mono, Panel, Stat } from "../components/ui";

const LANGS: Language[] = ["fr", "zh", "yue"];

function suiteLabel(s: string) {
  return s.startsWith("topic:") ? `Topic · ${s.slice(6)}` : s.charAt(0).toUpperCase() + s.slice(1);
}

function ago(ts: number) {
  const s = Math.max(0, Date.now() / 1000 - ts);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return new Date(ts * 1000).toLocaleDateString();
}

/** Fail / unsure / pass as one proportional bar. */
export function StackedBar({ counts, className = "h-2" }: { counts: Counts; className?: string }) {
  const total = counts.fail + counts.unresolved + counts.pass;
  const w = (n: number) => `${total ? (100 * n) / total : 0}%`;
  return (
    <div
      className={`flex overflow-hidden rounded-full bg-ink/[0.06] ${className}`}
      role="img"
      aria-label={`${counts.fail} fail, ${counts.unresolved} unsure, ${counts.pass} pass`}
    >
      <div className="bg-fail" style={{ width: w(counts.fail) }} />
      <div className="bg-amber-500" style={{ width: w(counts.unresolved) }} />
      <div className="bg-pass" style={{ width: w(counts.pass) }} />
    </div>
  );
}

function CountsText({ counts }: { counts: Counts }) {
  return (
    <Mono className="text-xs">
      <span className="text-fail">{counts.fail}</span>
      <span className="text-faint"> / </span>
      <span className="text-warn">{counts.unresolved}</span>
      <span className="text-faint"> / </span>
      <span className="text-pass">{counts.pass}</span>
    </Mono>
  );
}

export default function TestRunPage() {
  const meta = useMeta();
  const [langs, setLangs] = useState<Language[]>(["fr", "zh", "yue"]);
  const [suite, setSuite] = useState("smoke");
  const [run, setRun] = useState<Run | null>(null);
  const [runs, setRuns] = useState<Run[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [starting, setStarting] = useState(false);

  const loadRuns = () => api.runs().then((r) => setRuns(r.runs), setError);
  useEffect(() => {
    loadRuns();
  }, []);

  useEffect(() => {
    if (!run || run.status !== "running") return;
    const t = setInterval(() => {
      api.run(run.id).then((r) => {
        setRun(r);
        if (r.status !== "running") loadRuns();
      }, setError);
    }, 700);
    return () => clearInterval(t);
  }, [run]);

  const start = async () => {
    setError(null);
    setStarting(true);
    try {
      const { id } = await api.createRun(langs, suite);
      setRun(await api.run(id));
    } catch (e) {
      setError(e);
    } finally {
      setStarting(false);
    }
  };

  const toggle = (l: Language) => setLangs((cur) => (cur.includes(l) ? cur.filter((x) => x !== l) : [...cur, l]));
  const suites: [string, number][] = meta ? Object.entries(meta.suites) : [["smoke", 0]];
  const shown = run ?? runs?.[0] ?? null;

  return (
    <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,360px)_1fr]">
      <Panel title="New run" className="lg:sticky lg:top-[92px]">
        <form
          className="space-y-5"
          onSubmit={(e) => {
            e.preventDefault();
            start();
          }}
        >
          <fieldset>
            <legend className="label mb-2">Languages</legend>
            <div className="flex flex-wrap gap-1.5">
              {LANGS.map((l) => (
                <Chip key={l} active={langs.includes(l)} onClick={() => toggle(l)}>
                  {LANG_LABEL[l]}
                </Chip>
              ))}
            </div>
          </fieldset>
          <fieldset>
            <legend className="label mb-2">Suite</legend>
            <div className="max-h-64 space-y-1 overflow-y-auto">
              {suites.map(([s, n]) => (
                <label
                  key={s}
                  className={`flex cursor-pointer items-center justify-between rounded-lg px-3 py-2 text-sm ring-1 ring-inset transition-colors ${
                    suite === s ? "bg-white ring-accent/50" : "ring-transparent hover:bg-white/60"
                  }`}
                >
                  <span className="flex items-center gap-2.5">
                    <input type="radio" name="suite" value={s} checked={suite === s} onChange={() => setSuite(s)} className="accent-[var(--color-accent)]" />
                    {suiteLabel(s)}
                  </span>
                  {n > 0 && <Mono className="text-xs text-muted">{n} q</Mono>}
                </label>
              ))}
            </div>
          </fieldset>
          <Button type="submit" variant="primary" className="w-full" disabled={langs.length === 0 || starting || run?.status === "running"}>
            {starting ? "Starting…" : run?.status === "running" ? "Running…" : "Start run"}
          </Button>
          <p className="text-xs leading-relaxed text-muted">
            Sends scripted questions to the sample Maple Bank bot (<Mono>{meta?.chatbot ?? "…"}</Mono>) and checks every reply. Results land in the review queue.
          </p>
        </form>
      </Panel>

      <div className="space-y-5">
        {error ? <ErrorNote error={error} /> : null}
        <Panel
          title={shown ? (run ? "Current run" : "Latest run") : "Runs"}
          actions={
            shown && (
              <span className="text-xs text-muted">
                {suiteLabel(shown.suite)} · {shown.languages.map((l) => l.toUpperCase()).join(" ")} · <Mono>{shown.id}</Mono>
              </span>
            )
          }
        >
          {!shown ? (
            runs === null ? (
              <Loading />
            ) : (
              <Empty title="No runs yet">Pick languages and a suite, then start a run.</Empty>
            )
          ) : (
            <div className="space-y-5">
              <div>
                <div className="mb-1.5 flex items-baseline justify-between text-sm">
                  <span className="font-medium capitalize">{shown.status}</span>
                  <Mono className="text-muted">
                    {shown.done} / {shown.total}
                  </Mono>
                </div>
                <div
                  className="h-1.5 overflow-hidden rounded-full bg-ink/[0.06]"
                  role="progressbar"
                  aria-valuemin={0}
                  aria-valuemax={shown.total}
                  aria-valuenow={shown.done}
                  aria-label="Run progress"
                >
                  <div className="h-full rounded-full bg-accent transition-all" style={{ width: `${shown.total ? (100 * shown.done) / shown.total : 0}%` }} />
                </div>
              </div>
              <div className="grid grid-cols-3 gap-3">
                <Stat label="Fail" value={shown.counts.fail} tone="fail" />
                <Stat label="Unsure" value={shown.counts.unresolved} tone="unknown" />
                <Stat label="Pass" value={shown.counts.pass} tone="pass" />
              </div>
              {shown.error && <ErrorNote error={shown.error} />}
              <div className="space-y-2.5">
                {Object.entries(shown.by_language).map(([l, c]) => (
                  <div key={l} className="grid grid-cols-[48px_1fr_auto] items-center gap-3">
                    <LangCode lang={l as Language} />
                    <StackedBar counts={c} />
                    <CountsText counts={c} />
                  </div>
                ))}
              </div>
              <div className="flex flex-wrap gap-2">
                {shown.counts.fail > 0 && (
                  <Link
                    to={`/review?run_id=${shown.id}&recommendation=fail`}
                    className="inline-flex items-center gap-2 rounded-full bg-accent px-4 py-2 text-sm font-medium text-white shadow-sm shadow-accent/25 hover:bg-accent-strong"
                  >
                    Review {shown.counts.fail} failures →
                  </Link>
                )}
                <Link to={`/review?run_id=${shown.id}`} className="inline-flex items-center rounded-full bg-white/90 px-4 py-2 text-sm font-medium ring-1 ring-inset ring-line hover:bg-white">
                  Open all {shown.total} in queue
                </Link>
              </div>
            </div>
          )}
        </Panel>
        <Panel title="History" bodyClassName="px-2 pb-2 pt-2">
          {runs === null ? (
            <Loading />
          ) : runs.length === 0 ? (
            <div className="p-3">
              <Empty title="No runs yet" />
            </div>
          ) : (
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left">
                  <th className="label px-3 py-2">Suite</th>
                  <th className="label px-3 py-2">Languages</th>
                  <th className="label hidden px-3 py-2 sm:table-cell">When</th>
                  <th className="label w-1/4 px-3 py-2">Results</th>
                  <th className="label px-3 py-2 text-right">F / U / P</th>
                </tr>
              </thead>
              <tbody>
                {runs.map((r) => (
                  <tr key={r.id} className="border-t border-ink/5 hover:bg-white/50">
                    <td className="px-3 py-2.5">
                      <Link to={`/review?run_id=${r.id}`} className="font-medium text-ink hover:text-accent">
                        {suiteLabel(r.suite)}
                      </Link>
                      {r.mock && <span className="ml-2 text-xs text-muted">demo</span>}
                    </td>
                    <td className="px-3 py-2.5">
                      <span className="flex gap-1">
                        {r.languages.map((l) => (
                          <LangCode key={l} lang={l} />
                        ))}
                      </span>
                    </td>
                    <td className="hidden px-3 py-2.5 text-muted sm:table-cell">{ago(r.created_at)}</td>
                    <td className="px-3 py-2.5">
                      <StackedBar counts={r.counts} className="h-1.5" />
                    </td>
                    <td className="px-3 py-2.5 text-right">
                      <CountsText counts={r.counts} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Panel>
      </div>
    </div>
  );
}
