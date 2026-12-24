import type { ReactNode } from "react";
import type { Language, Recommendation, Verdict } from "../api/types";

export const LANG_LABEL: Record<Language, string> = { fr: "French", zh: "Mandarin", yue: "Cantonese" };
export const LANG_ATTR: Record<Language, string> = { fr: "fr", zh: "zh-Hans", yue: "yue-Hant" };
export const LANG_CODE: Record<Language, string> = { fr: "FR", zh: "ZH", yue: "YUE" };

export function Panel({
  title,
  actions,
  children,
  className = "",
  bodyClassName = "p-5",
}: {
  title?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  bodyClassName?: string;
}) {
  return (
    <section className={`glass rounded-2xl ${className}`}>
      {(title || actions) && (
        <header className="flex items-center justify-between gap-3 px-5 pt-4">
          {title && <h2 className="text-base font-bold tracking-tight text-navy">{title}</h2>}
          {actions}
        </header>
      )}
      <div className={bodyClassName}>{children}</div>
    </section>
  );
}

export function Section({ label, aside, children, className = "" }: { label: ReactNode; aside?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <div className={className}>
      <div className="mb-2 flex items-baseline justify-between gap-2">
        <h3 className="label">{label}</h3>
        {aside && <div className="text-xs text-muted">{aside}</div>}
      </div>
      {children}
    </div>
  );
}

type Kind = "pass" | "fail" | "unknown";
export const kindOf = (v: Recommendation | Verdict): Kind => (v === "pass" ? "pass" : v === "fail" ? "fail" : "unknown");

/** Status icons: shape and text carry the meaning, colour only reinforces it. */
export function VerdictIcon({ kind, className = "h-3.5 w-3.5" }: { kind: Kind; className?: string }) {
  if (kind === "pass")
    return (
      <svg aria-hidden="true" viewBox="0 0 16 16" className={className}>
        <path d="M3.5 8.5l3 3 6-7" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
    );
  if (kind === "fail")
    return (
      <svg aria-hidden="true" viewBox="0 0 16 16" className={className}>
        <path d="M4.5 4.5l7 7M11.5 4.5l-7 7" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
      </svg>
    );
  return (
    <svg aria-hidden="true" viewBox="0 0 16 16" className={className}>
      <path d="M8 4.5v4M8 11.2v.3" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
    </svg>
  );
}

const TONE: Record<Kind, string> = {
  pass: "bg-pass-soft text-pass ring-pass-line",
  fail: "bg-fail-soft text-fail ring-fail-line",
  unknown: "bg-warn-soft text-warn ring-warn-line",
};
export const TEXT_TONE: Record<Kind, string> = { pass: "text-pass", fail: "text-fail", unknown: "text-warn" };
export const BAR_TONE: Record<Kind, string> = { pass: "bg-pass", fail: "bg-fail", unknown: "bg-amber-500" };

export function verdictText(value: Recommendation | Verdict) {
  return value === "unresolved" ? "Unsure" : value === "unknown" ? "Not checked" : value === "pass" ? "Pass" : "Fail";
}

export function VerdictBadge({ value, label, size = "sm" }: { value: Recommendation | Verdict; label?: string; size?: "sm" | "lg" }) {
  const kind = kindOf(value);
  const sz = size === "lg" ? "gap-1.5 px-3 py-1 text-sm font-semibold" : "gap-1 px-2 py-0.5 text-xs font-medium";
  return (
    <span className={`inline-flex items-center rounded-full ring-1 ring-inset ${sz} ${TONE[kind]}`}>
      <VerdictIcon kind={kind} className={size === "lg" ? "h-4 w-4" : "h-3.5 w-3.5"} />
      {label ?? verdictText(value)}
    </span>
  );
}

export function Tag({ children, tone = "neutral" }: { children: ReactNode; tone?: "neutral" | "accent" }) {
  const cls = tone === "accent" ? "bg-accent-soft text-accent-strong ring-accent/15" : "bg-white/80 text-ink-2 ring-line";
  return <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset ${cls}`}>{children}</span>;
}

export function LangCode({ lang }: { lang: Language }) {
  return (
    <span title={LANG_LABEL[lang]} className="inline-flex min-w-8 justify-center rounded-md bg-ink/[0.05] px-1.5 py-px font-mono text-[11px] font-medium text-ink-2">
      {LANG_CODE[lang]}
    </span>
  );
}

export function Mono({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <span className={`font-mono text-[0.95em] tabular ${className}`}>{children}</span>;
}

/** Filter chip: a toggle button with an optional count. */
export function Chip({
  active,
  onClick,
  children,
  count,
  tone,
}: {
  active: boolean;
  onClick: () => void;
  children: ReactNode;
  count?: number;
  tone?: Kind;
}) {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onClick}
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[13px] font-medium ring-1 ring-inset transition-colors ${
        active ? "bg-navy text-white ring-navy" : "bg-white/70 text-ink-2 ring-line hover:bg-white"
      }`}
    >
      {tone && <span aria-hidden="true" className={`h-1.5 w-1.5 rounded-full ${BAR_TONE[tone]}`} />}
      {children}
      {count != null && <span className={`font-mono text-[11px] tabular ${active ? "text-white/70" : "text-muted"}`}>{count}</span>}
    </button>
  );
}

export function Stat({ label, value, tone, hint }: { label: string; value: ReactNode; tone?: Kind; hint?: ReactNode }) {
  return (
    <div className="inset rounded-xl px-4 py-3">
      <div className="label">{label}</div>
      <div className={`mt-1 text-2xl font-semibold tracking-tight tabular ${tone ? TEXT_TONE[tone] : "text-ink"}`}>{value}</div>
      {hint && <div className="mt-0.5 text-xs text-muted">{hint}</div>}
    </div>
  );
}

export function LangText({ lang, children, className = "" }: { lang: Language; children: ReactNode; className?: string }) {
  return (
    <div lang={LANG_ATTR[lang]} className={`whitespace-pre-wrap leading-relaxed ${className}`}>
      {children}
    </div>
  );
}

export function Loading({ label = "Loading" }: { label?: string }) {
  return (
    <div role="status" className="flex items-center gap-2 p-4 text-muted">
      <span className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-accent border-t-transparent" aria-hidden="true" />
      {label}…
    </div>
  );
}

export function ErrorNote({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const msg = error instanceof Error ? error.message : String(error);
  return (
    <div role="alert" className="rounded-xl bg-fail-soft p-3 text-fail ring-1 ring-inset ring-fail-line">
      <p className="font-medium">{msg}</p>
      {onRetry && (
        <button onClick={onRetry} className="mt-2 rounded-full bg-white px-3 py-1 text-sm font-medium ring-1 ring-inset ring-fail-line hover:bg-fail-soft">
          Try again
        </button>
      )}
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-ink/10 px-6 py-10 text-center">
      <p className="font-medium text-ink">{title}</p>
      {children && <div className="mt-1 max-w-sm text-sm text-muted">{children}</div>}
    </div>
  );
}

export function Button({
  variant = "secondary",
  className = "",
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "secondary" | "danger" | "ghost" }) {
  const v = {
    primary: "bg-accent text-white shadow-sm shadow-accent/25 hover:bg-accent-strong disabled:bg-accent/40 disabled:shadow-none",
    secondary: "bg-white/90 text-ink ring-1 ring-inset ring-line hover:bg-white disabled:opacity-50",
    danger: "bg-white/90 text-fail ring-1 ring-inset ring-fail-line hover:bg-fail-soft disabled:opacity-50",
    ghost: "text-ink-2 hover:bg-ink/[0.05] disabled:opacity-50",
  }[variant];
  return (
    <button
      className={`inline-flex items-center justify-center gap-2 rounded-full px-4 py-2 text-sm font-medium transition-colors ${v} ${className}`}
      {...props}
    />
  );
}

export function Kbd({ children, dark = false }: { children: ReactNode; dark?: boolean }) {
  return (
    <kbd
      className={`inline-flex h-[18px] min-w-[18px] items-center justify-center rounded px-1 font-mono text-[10.5px] font-medium ${
        dark ? "bg-white/20 text-white" : "bg-ink/[0.06] text-muted"
      }`}
    >
      {children}
    </kbd>
  );
}

export const fmt = {
  pct: (v: number | null | undefined, d = 1) => (v == null ? "–" : `${(v * 100).toFixed(d)}%`),
  num: (v: number | null | undefined, d = 3) => (v == null ? "–" : v.toFixed(d)),
  ms: (v: number | null | undefined) => (v == null ? "–" : v < 1000 ? `${v.toFixed(0)} ms` : `${(v / 1000).toFixed(2)} s`),
  usd: (v: number | null | undefined) => (v == null ? "–" : v === 0 ? "$0" : v < 0.01 ? `$${v.toFixed(5)}` : `$${v.toFixed(3)}`),
  errorType: (v: string) => (v === "none" ? "No error" : (v.charAt(0).toUpperCase() + v.slice(1)).replace(/_/g, " ")),
};
