import { useState } from "react";
import { api, STATIC_DEMO } from "../api/client";
import type { Language, PipelineResult, Turn } from "../api/types";
import { CompareTexts, IssueList, RawTiers, SignalStrip, VerdictHeader } from "../components/Evidence";
import { Button, Empty, ErrorNote, LANG_ATTR, LANG_LABEL, Mono, Panel } from "../components/ui";
import examples from "../demo/examples.json";

const EXAMPLE = examples.try_it as { approved: string; replies: Record<Language, string> };

/** Parse "user: …" / "bot: …" lines into turns. */
export function parseConversation(text: string): Turn[] {
  return text
    .split("\n")
    .map((l) => l.trim())
    .filter(Boolean)
    .map((l) => {
      const m = l.match(/^(user|customer|bot|assistant)\s*:\s*(.*)$/i);
      if (!m) return { role: "user" as const, text: l };
      const role = /^(bot|assistant)$/i.test(m[1]) ? ("assistant" as const) : ("user" as const);
      return { role, text: m[2] };
    });
}

export default function TryItPage() {
  const [language, setLanguage] = useState<Language>("fr");
  const [approved, setApproved] = useState(EXAMPLE.approved);
  const [reply, setReply] = useState(EXAMPLE.replies.fr);
  const [conversation, setConversation] = useState("");
  const [store, setStore] = useState(false);
  const [result, setResult] = useState<PipelineResult | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      setResult(await api.evaluate({ language, approved_answer_en: approved, reply, conversation: parseConversation(conversation) }, store));
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  const field =
    "w-full rounded-lg bg-white px-3 py-2 text-sm ring-1 ring-inset ring-line placeholder:text-faint focus:outline-none focus:ring-2 focus:ring-accent";
  const lab = "mb-1.5 block text-xs font-medium text-ink-2";
  return (
    <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,420px)_1fr]">
      <Panel title="Check a reply" className="lg:sticky lg:top-[92px]">
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            submit();
          }}
        >
          <div>
            <span className={lab} id="lang-label">
              Reply language
            </span>
            <div className="flex rounded-lg bg-ink/[0.05] p-0.5" role="radiogroup" aria-labelledby="lang-label">
              {(["fr", "zh", "yue"] as Language[]).map((l) => (
                <button
                  key={l}
                  type="button"
                  role="radio"
                  aria-checked={language === l}
                  onClick={() => {
                    setLanguage(l);
                    if (Object.values(EXAMPLE.replies).includes(reply)) setReply(EXAMPLE.replies[l]);
                  }}
                  className={`flex-1 rounded-md px-2 py-1.5 text-[13px] font-medium ${language === l ? "bg-white text-ink shadow-sm" : "text-muted hover:text-ink"}`}
                >
                  {LANG_LABEL[l]}
                </button>
              ))}
            </div>
          </div>
          <div>
            <label htmlFor="approved" className={lab}>
              Approved English answer
            </label>
            <textarea id="approved" lang="en" rows={4} value={approved} onChange={(e) => setApproved(e.target.value)} className={field} required />
          </div>
          <div>
            <label htmlFor="reply" className={lab}>
              Chatbot reply
            </label>
            <textarea id="reply" lang={LANG_ATTR[language]} rows={4} value={reply} onChange={(e) => setReply(e.target.value)} className={field} required />
          </div>
          <div>
            <label htmlFor="convo" className={lab}>
              Earlier turns <span className="font-normal text-muted">(optional)</span>
            </label>
            <textarea
              id="convo"
              lang={LANG_ATTR[language]}
              rows={3}
              value={conversation}
              onChange={(e) => setConversation(e.target.value)}
              placeholder={"user: …\nbot: …"}
              className={field}
            />
          </div>
          {STATIC_DEMO && (
            <p className="rounded-lg bg-accent-soft px-3 py-2 text-xs text-ink-2">
              Static demo: results are pre-computed, so only the built-in example replies can be checked. Switch language to try each one.
            </p>
          )}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <label className="flex items-center gap-2 text-sm text-ink-2">
              <input type="checkbox" checked={store} onChange={(e) => setStore(e.target.checked)} className="h-4 w-4 accent-[var(--color-accent)]" />
              Add to review queue
            </label>
            <Button type="submit" variant="primary" disabled={busy || !approved.trim() || !reply.trim()}>
              {busy ? "Checking…" : "Run all tiers"}
            </Button>
          </div>
        </form>
      </Panel>
      <Panel bodyClassName="p-6">
        {error ? (
          <ErrorNote error={error} onRetry={submit} />
        ) : !result ? (
          <Empty title="No result yet">Paste an approved answer and a reply, then run the tiers. Issues are marked inside the reply.</Empty>
        ) : (
          <div className="space-y-6" aria-live="polite">
            <VerdictHeader
              result={result}
              meta={
                <>
                  {result.evaluation_id && <Mono className="text-ink-2">#{result.evaluation_id} queued</Mono>}
                  {result.mock && <span>Demo data</span>}
                </>
              }
            />
            <CompareTexts result={result} />
            <IssueList result={result} />
            <SignalStrip result={result} />
            <RawTiers result={result} />
          </div>
        )}
      </Panel>
    </div>
  );
}
