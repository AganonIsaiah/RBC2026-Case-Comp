import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import type { Language, Recommendation, ReviewDetail, ReviewSummary } from "../api/types";
import { CompareTexts, IssueList, RawTiers, SignalStrip, VerdictHeader } from "../components/Evidence";
import { queueAction, step } from "../components/keyboard";
import {
  BAR_TONE,
  Button,
  Chip,
  Empty,
  ErrorNote,
  fmt,
  kindOf,
  Kbd,
  LANG_LABEL,
  LangCode,
  LangText,
  Loading,
  Mono,
  Panel,
  TEXT_TONE,
  verdictText,
} from "../components/ui";

const ERROR_TYPES = [
  "wrong_number", "wrong_currency", "dropped_negation", "missing_clause", "added_claim", "wrong_term",
  "ignores_earlier_turn", "contradicts_earlier_turn", "wrong_formality", "unnatural_phrasing", "wrong_language_variety",
];
const RECS: Recommendation[] = ["fail", "unresolved", "pass"];
const LANGS: Language[] = ["fr", "zh", "yue"];
type StatusFilter = "pending" | "done" | "all";

function QueueRow({ it, selected, onSelect }: { it: ReviewSummary; selected: boolean; onSelect: () => void }) {
  const kind = kindOf(it.recommendation);
  const decided = it.status !== "pending";
  return (
    <li
      data-id={it.id}
      role="option"
      aria-selected={selected}
      tabIndex={0}
      onClick={onSelect}
      onKeyDown={(e) => e.key === "Enter" && onSelect()}
      className={`relative cursor-pointer rounded-xl py-2.5 pl-4 pr-3 transition-colors ${
        selected ? "bg-white shadow-sm ring-1 ring-accent/40" : "hover:bg-white/60"
      } ${decided && !selected ? "opacity-55" : ""}`}
    >
      <span aria-hidden="true" className={`absolute inset-y-2.5 left-1.5 w-[3px] rounded-full ${BAR_TONE[kind]}`} />
      <div className="flex items-center gap-2">
        <span className={`text-[13px] font-semibold ${TEXT_TONE[kind]}`}>{verdictText(it.recommendation)}</span>
        <span className="min-w-0 flex-1 truncate text-[13px] text-ink-2">{it.error_type !== "none" ? fmt.errorType(it.error_type) : ""}</span>
      </div>
      <LangText lang={it.language} className="mt-0.5 truncate !whitespace-nowrap text-[13px] text-muted">
        {it.reply_preview}
      </LangText>
      <div className="mt-1 flex items-center gap-2">
        <LangCode lang={it.language} />
        <Mono className="text-[11px] text-faint">#{it.id}</Mono>
        {decided && <span className="ml-auto text-[11px] font-medium text-muted">{it.status === "approved" ? "✓ Approved" : "✕ Rejected"}</span>}
      </div>
    </li>
  );
}

function DecisionBar({
  detail,
  onDecided,
  reasonRef,
}: {
  detail: ReviewDetail;
  onDecided: (d: ReviewDetail) => void;
  reasonRef: React.RefObject<HTMLTextAreaElement | null>;
}) {
  const lang = detail.result.input.language;
  const [reason, setReason] = useState("");
  const [corrected, setCorrected] = useState("");
  const [showFix, setShowFix] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    setReason("");
    setCorrected("");
    setShowFix(false);
    setError(null);
  }, [detail.id]);

  const decide = async (decision: "approve" | "reject") => {
    if (decision === "reject" && !reason.trim()) {
      setError(new Error("Add a reason before rejecting."));
      reasonRef.current?.focus();
      return;
    }
    setBusy(true);
    setError(null);
    try {
      onDecided(await api.decide(detail.id, decision, reason, corrected));
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  // The page-level keyboard handler (A / R) dispatches this event.
  useEffect(() => {
    const handler = (e: Event) => decide((e as CustomEvent<"approve" | "reject">).detail);
    window.addEventListener("polybot:decide", handler);
    return () => window.removeEventListener("polybot:decide", handler);
  });

  const last = detail.decisions[detail.decisions.length - 1];
  const field =
    "rounded-lg bg-white px-3 py-2 text-sm ring-1 ring-inset ring-line placeholder:text-faint focus:outline-none focus:ring-2 focus:ring-accent";
  return (
    <form onSubmit={(e) => e.preventDefault()} aria-label="Human decision" className="space-y-2">
      <div className="flex flex-wrap items-start gap-2">
        <label htmlFor="reason" className="sr-only">
          Reason (required to reject)
        </label>
        <textarea
          id="reason"
          ref={reasonRef}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          rows={1}
          placeholder="Reason (required to reject)"
          className={`min-h-[38px] min-w-[220px] flex-1 resize-y ${field}`}
        />
        <Button type="button" variant="danger" disabled={busy} onClick={() => decide("reject")}>
          Reject <Kbd>R</Kbd>
        </Button>
        <Button type="button" variant="primary" disabled={busy} onClick={() => decide("approve")}>
          Approve <Kbd dark>A</Kbd>
        </Button>
      </div>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted">
        <button type="button" className="font-medium text-accent hover:underline" onClick={() => setShowFix((v) => !v)} aria-expanded={showFix}>
          {showFix ? "Hide corrected reply" : "Add corrected reply"}
        </button>
        {last && (
          <span>
            Last decision: <b className="text-ink-2">{last.decision === "approve" ? "approved" : "rejected"}</b>
            {last.reason && <> · {last.reason}</>} · {new Date(last.created_at * 1000).toLocaleString()}
          </span>
        )}
      </div>
      {showFix && (
        <div>
          <label htmlFor="corrected" className="sr-only">
            Corrected reply (optional)
          </label>
          <textarea
            id="corrected"
            lang={lang === "fr" ? "fr" : lang === "zh" ? "zh-Hans" : "yue-Hant"}
            value={corrected}
            onChange={(e) => setCorrected(e.target.value)}
            rows={2}
            placeholder="Corrected reply (optional)"
            className={`w-full ${field}`}
          />
        </div>
      )}
      {error ? <ErrorNote error={error} /> : null}
    </form>
  );
}

function Detail({ detail, onDecided, reasonRef }: { detail: ReviewDetail; onDecided: (d: ReviewDetail) => void; reasonRef: React.RefObject<HTMLTextAreaElement | null> }) {
  const r = detail.result;
  return (
    <div className="space-y-6">
      <div className="space-y-4">
        <VerdictHeader
          result={r}
          meta={
            <>
              <Mono className="text-ink-2">#{detail.id}</Mono>
              <span>{LANG_LABEL[r.input.language]}</span>
              {detail.status !== "pending" && <span className="font-medium text-ink-2">{detail.status === "approved" ? "Approved" : "Rejected"}</span>}
              {r.mock && <span>Demo data</span>}
            </>
          }
        />
        <DecisionBar detail={detail} onDecided={onDecided} reasonRef={reasonRef} />
      </div>
      <CompareTexts result={r} />
      <IssueList result={r} />
      <SignalStrip result={r} />
      <RawTiers result={r} />
    </div>
  );
}

export default function ReviewQueuePage() {
  const [params, setParams] = useSearchParams();
  const runId = params.get("run_id") ?? "";
  const errorType = params.get("error_type") ?? "";
  const language = (params.get("language") ?? "") as Language | "";
  const rec = (params.get("recommendation") ?? "") as Recommendation | "";
  const status = (params.get("status") ?? "pending") as StatusFilter;

  const [all, setAll] = useState<ReviewSummary[] | null>(null);
  const [listError, setListError] = useState<unknown>(null);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [detail, setDetail] = useState<ReviewDetail | null>(null);
  const [detailError, setDetailError] = useState<unknown>(null);
  const reasonRef = useRef<HTMLTextAreaElement | null>(null);
  const listRef = useRef<HTMLUListElement | null>(null);

  const setParam = (k: string, v: string) => {
    const next = new URLSearchParams(params);
    if (v) next.set(k, v);
    else next.delete(k);
    setParams(next, { replace: true });
  };

  const load = useCallback(() => {
    setListError(null);
    api.reviews({ run_id: runId, error_type: errorType }).then((r) => setAll(r.items), setListError);
  }, [runId, errorType]);
  useEffect(load, [load]);

  // Client-side filters, so switching is instant and every chip shows a live count.
  const byStatus = useMemo(
    () => (all ?? []).filter((x) => status === "all" || (status === "pending" ? x.status === "pending" : x.status !== "pending")),
    [all, status],
  );
  const byLang = useMemo(() => byStatus.filter((x) => !language || x.language === language), [byStatus, language]);
  const items = useMemo(() => byLang.filter((x) => !rec || x.recommendation === rec), [byLang, rec]);
  const index = items.findIndex((x) => x.id === selectedId);

  // Keep a valid selection as filters change. When the list empties (for example the last
  // pending reply was just decided), the current reply stays open.
  useEffect(() => {
    if (items.length && index === -1) setSelectedId(items[0].id);
  }, [items, index]);

  useEffect(() => {
    if (selectedId == null) {
      setDetail(null);
      return;
    }
    setDetailError(null);
    api.review(selectedId).then(setDetail, setDetailError);
    listRef.current?.querySelector<HTMLElement>(`[data-id="${selectedId}"]`)?.scrollIntoView?.({ block: "nearest" });
  }, [selectedId]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const action = queueAction(e);
      if (!action || !items.length) return;
      e.preventDefault();
      if (action === "next" || action === "prev") setSelectedId(items[step(index, items.length, action)].id);
      else window.dispatchEvent(new CustomEvent("polybot:decide", { detail: action }));
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [items, index]);

  const onDecided = (d: ReviewDetail) => {
    // Advance to the next item, then record the decision.
    const next = items[index + 1] ?? items[index - 1];
    setAll((cur) => cur && cur.map((x) => (x.id === d.id ? { ...x, status: d.status } : x)));
    if (next && next.id !== d.id) setSelectedId(next.id);
    else setDetail(d);
  };

  const count = (pred: (x: ReviewSummary) => boolean, src: ReviewSummary[]) => src.filter(pred).length;
  const pendingTotal = count((x) => x.status === "pending", all ?? []);
  const segBtn = (on: boolean) => `rounded-md px-2.5 py-1 text-xs font-medium ${on ? "bg-white text-ink shadow-sm" : "text-muted hover:text-ink"}`;

  return (
    <div className="grid items-start gap-5 lg:grid-cols-[minmax(320px,400px)_1fr]">
      <Panel
        className="lg:sticky lg:top-[92px]"
        title={
          <span className="flex items-baseline gap-2">
            Review queue
            {all && <span className="text-sm font-normal text-muted">{pendingTotal} pending</span>}
          </span>
        }
        actions={
          <span className="hidden items-center gap-1 text-xs text-muted sm:flex">
            <Kbd>J</Kbd>
            <Kbd>K</Kbd> to move
          </span>
        }
        bodyClassName="p-3"
      >
        <div className="space-y-2 px-2 pb-3">
          <div className="flex flex-wrap gap-1.5" role="group" aria-label="Recommendation">
            <Chip active={!rec} onClick={() => setParam("recommendation", "")} count={byLang.length}>
              All
            </Chip>
            {RECS.map((r) => (
              <Chip key={r} active={rec === r} onClick={() => setParam("recommendation", rec === r ? "" : r)} count={count((x) => x.recommendation === r, byLang)} tone={kindOf(r)}>
                {verdictText(r)}
              </Chip>
            ))}
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            <div className="flex rounded-lg bg-ink/[0.05] p-0.5" role="group" aria-label="Status">
              {(["pending", "done", "all"] as StatusFilter[]).map((s) => (
                <button key={s} type="button" aria-pressed={status === s} onClick={() => setParam("status", s === "pending" ? "" : s)} className={`capitalize ${segBtn(status === s)}`}>
                  {s}
                </button>
              ))}
            </div>
            <div className="flex rounded-lg bg-ink/[0.05] p-0.5" role="group" aria-label="Language">
              {(["", ...LANGS] as (Language | "")[]).map((l) => (
                <button
                  key={l || "all"}
                  type="button"
                  aria-pressed={language === l}
                  onClick={() => setParam("language", l)}
                  className={`font-mono !text-[11px] ${segBtn(language === l)}`}
                  title={l ? LANG_LABEL[l] : "All languages"}
                >
                  {l ? l.toUpperCase() : "ALL"}
                </button>
              ))}
            </div>
            <label className="sr-only" htmlFor="f-type">
              Error type
            </label>
            <select
              id="f-type"
              value={errorType}
              onChange={(e) => setParam("error_type", e.target.value)}
              className="min-w-0 flex-1 rounded-lg bg-white/80 px-2 py-1 text-xs text-ink-2 ring-1 ring-inset ring-line"
            >
              <option value="">Any error type</option>
              <option value="none">No error</option>
              {ERROR_TYPES.map((t) => (
                <option key={t} value={t}>
                  {fmt.errorType(t)}
                </option>
              ))}
            </select>
          </div>
          {runId && (
            <p className="text-xs text-muted">
              Run <Mono>{runId}</Mono> ·{" "}
              <button className="font-medium text-accent hover:underline" onClick={() => setParam("run_id", "")}>
                show all runs
              </button>
            </p>
          )}
        </div>
        {listError ? (
          <ErrorNote error={listError} onRetry={load} />
        ) : all === null ? (
          <Loading />
        ) : items.length === 0 ? (
          <Empty title={all.length ? "Nothing matches these filters" : "Nothing to review"}>
            {all.length ? "Try another status or language." : "Start a run, or check a reply in Try it with “add to queue”."}
          </Empty>
        ) : (
          <ul ref={listRef} role="listbox" aria-label="Replies to review" className="max-h-[60vh] space-y-1 overflow-y-auto pr-1 lg:max-h-[calc(100vh-290px)]">
            {items.map((it) => (
              <QueueRow key={it.id} it={it} selected={it.id === selectedId} onSelect={() => setSelectedId(it.id)} />
            ))}
          </ul>
        )}
      </Panel>
      <Panel bodyClassName="p-6">
        {detailError ? (
          <ErrorNote error={detailError} />
        ) : selectedId == null ? (
          <Empty title="Select a reply">Use J and K to move through the queue.</Empty>
        ) : !detail || detail.id !== selectedId ? (
          <Loading />
        ) : (
          <Detail detail={detail} onDecided={onDecided} reasonRef={reasonRef} />
        )}
      </Panel>
    </div>
  );
}
