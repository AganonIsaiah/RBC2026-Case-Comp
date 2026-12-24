import type { Finding } from "../api/types";

export interface Segment {
  text: string;
  severity?: "error" | "warning";
  message?: string;
}

interface Range {
  start: number;
  end: number;
  severity: "error" | "warning";
  message: string;
}

// Checks whose `found` value is literal reply text (numbers report a normalised value instead).
const LITERAL_CHECKS = new Set(["glossary", "formality", "spelling"]);
const LATIN = /^[\p{Script=Latin}'’-]+$/u;

function literalRanges(reply: string, token: string): [number, number][] {
  const t = token.trim();
  if (!t) return [];
  const out: [number, number][] = [];
  if (LATIN.test(t)) {
    // Whole word, case-insensitive, for Latin-script tokens such as "tu".
    const esc = t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const re = new RegExp(`(?<![\\p{L}])${esc}(?![\\p{L}])`, "giu");
    for (const m of reply.matchAll(re)) out.push([m.index, m.index + m[0].length]);
  } else {
    let i = reply.indexOf(t);
    while (i !== -1) {
      out.push([i, i + t.length]);
      i = reply.indexOf(t, i + t.length);
    }
  }
  return out;
}

/**
 * Split a reply into plain and highlighted segments for error and warning findings.
 * Rule spans index the NFKC-normalised reply; they are used only when normalisation
 * keeps the length, so offsets still line up with the original text.
 */
export function highlightSegments(reply: string, findings: Finding[]): Segment[] {
  const spansAligned = reply.normalize("NFKC").length === reply.length;
  const ranges: Range[] = [];
  for (const f of findings) {
    if (f.severity !== "error" && f.severity !== "warning") continue;
    if (f.span && spansAligned) {
      const [s, e] = f.span;
      if (s >= 0 && e <= reply.length && e > s) ranges.push({ start: s, end: e, severity: f.severity, message: f.message });
    } else if (f.found && LITERAL_CHECKS.has(f.check)) {
      for (const tok of f.found.split(/,\s*/))
        for (const [s, e] of literalRanges(reply, tok)) ranges.push({ start: s, end: e, severity: f.severity, message: f.message });
    }
  }
  // Errors win over warnings; then earliest first. Overlapping ranges are dropped.
  ranges.sort((a, b) => (a.severity === b.severity ? a.start - b.start : a.severity === "error" ? -1 : 1));
  const kept: Range[] = [];
  for (const r of ranges) if (!kept.some((k) => r.start < k.end && k.start < r.end)) kept.push(r);
  kept.sort((a, b) => a.start - b.start);

  const segs: Segment[] = [];
  let pos = 0;
  for (const r of kept) {
    if (r.start > pos) segs.push({ text: reply.slice(pos, r.start) });
    segs.push({ text: reply.slice(r.start, r.end), severity: r.severity, message: r.message });
    pos = r.end;
  }
  if (pos < reply.length) segs.push({ text: reply.slice(pos) });
  return segs;
}

/** Mark English source terms that a glossary finding says are missing from the reply. */
export function approvedSegments(approved: string, findings: Finding[]): Segment[] {
  const ranges: [number, number, string][] = [];
  for (const f of findings) {
    const m = f.check === "glossary" && !f.found ? f.message.match(/'([^']+)'/) : null;
    if (!m) continue;
    const esc = m[1].replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    for (const hit of approved.matchAll(new RegExp(`(?<![\\p{L}])${esc}`, "giu"))) ranges.push([hit.index, hit.index + hit[0].length, f.message]);
  }
  ranges.sort((a, b) => a[0] - b[0]);
  const segs: Segment[] = [];
  let pos = 0;
  for (const [s0, e, msg] of ranges) {
    if (s0 < pos) continue;
    if (s0 > pos) segs.push({ text: approved.slice(pos, s0) });
    segs.push({ text: approved.slice(s0, e), severity: "warning", message: msg });
    pos = e;
  }
  if (pos < approved.length) segs.push({ text: approved.slice(pos) });
  return segs;
}
