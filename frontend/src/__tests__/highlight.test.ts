import { describe, expect, it } from "vitest";
import type { Finding } from "../api/types";
import { approvedSegments, highlightSegments } from "../components/highlight";

const f = (over: Partial<Finding>): Finding => ({
  check: "numbers", severity: "error", message: "m", error_type: null, dimension: null, expected: null, found: null, ...over,
});

const marked = (reply: string, fs: Finding[]) => highlightSegments(reply, fs).filter((s) => s.severity).map((s) => [s.text, s.severity]);

describe("highlightSegments", () => {
  it("uses rule spans and keeps the full text", () => {
    const reply = "Envoyez jusqu'à 300 $ par jour.";
    const segs = highlightSegments(reply, [f({ span: [16, 21] })]);
    expect(segs.map((s) => s.text).join("")).toBe(reply);
    expect(marked(reply, [f({ span: [16, 21] })])).toEqual([["300 $", "error"]]);
  });

  it("finds literal tokens for glossary and formality findings, whole words only", () => {
    const reply = "Tu peux vérifier ton compte. Statut: actif.";
    expect(marked(reply, [f({ check: "formality", severity: "warning", found: "tu, ton" })])).toEqual([
      ["Tu", "warning"],
      ["ton", "warning"],
    ]);
  });

  it("matches CJK substrings and ignores number findings without spans", () => {
    expect(marked("你好，你可以查看。", [f({ check: "formality", severity: "warning", found: "你" })])).toHaveLength(2);
    expect(marked("费用为50加元。", [f({ found: "50 DOLLAR" })])).toEqual([]);
  });

  it("prefers errors over overlapping warnings and skips info", () => {
    const reply = "abc 300 $ def";
    const out = marked(reply, [
      f({ check: "glossary", severity: "warning", found: "300" }),
      f({ span: [4, 9] }),
      f({ severity: "info", span: [0, 3] }),
    ]);
    expect(out).toEqual([["300 $", "error"]]);
  });

  it("drops spans when normalisation would shift offsets", () => {
    expect(marked("ﬁne 300 $", [f({ span: [4, 9] })])).toEqual([]);
  });
});

describe("approvedSegments", () => {
  it("marks the English term a glossary finding says is missing", () => {
    const segs = approvedSegments("Open a Chequing account online.", [
      f({ check: "glossary", severity: "warning", message: "Required term for 'chequing account' not found" }),
    ]);
    expect(segs.filter((s) => s.severity).map((s) => s.text)).toEqual(["Chequing account"]);
  });
});
