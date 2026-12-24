import { describe, expect, it } from "vitest";
import { type DemoData, inputKey, StaticBackend } from "../api/static";
import examples from "../demo/examples.json";
import type { EvalInput } from "../api/types";
import demo from "../../public/demo.json";

const data = demo as unknown as DemoData;

function backend(start = 1_000_000) {
  let t = start;
  const b = new StaticBackend(data, () => t);
  return { b, advance: (s: number) => (t += s) };
}

describe("static demo backend", () => {
  it("has a pre-computed answer for every built-in example", async () => {
    const { b } = backend();
    for (const s of examples.pipeline_samples) {
      for (const force of [false, true]) {
        const r = await b.evaluate(s.input as EvalInput, false, force);
        expect(r.input.reply).toBe(s.input.reply);
        expect(r.tiers.some((t) => t.tier === "llm")).toBe(force || r.route === "llm");
      }
    }
    for (const [lang, reply] of Object.entries(examples.try_it.replies)) {
      const inp = { language: lang, conversation: [], approved_answer_en: examples.try_it.approved, reply } as EvalInput;
      await expect(b.evaluate(inp, false, false)).resolves.toBeTruthy();
    }
  });

  it("explains that custom text needs the real backend", async () => {
    const { b } = backend();
    const inp: EvalInput = { language: "fr", conversation: [], approved_answer_en: "Hello.", reply: "Bonjour." };
    await expect(b.evaluate(inp, false, false)).rejects.toMatchObject({ status: 501 });
  });

  it("starts with a finished run whose replies fill the review queue", () => {
    const { b } = backend();
    const runs = b.listRuns().runs;
    expect(runs).toHaveLength(1);
    expect(runs[0].status).toBe("finished");
    const items = b.reviews({}).items;
    expect(items.length).toBe(runs[0].total);
    const rank = { unresolved: 0, fail: 1, pass: 2 };
    for (let i = 1; i < items.length; i++) expect(rank[items[i - 1].recommendation]).toBeLessThanOrEqual(rank[items[i].recommendation]);
  });

  it("filters the queue and records decisions", () => {
    const { b } = backend();
    const fr = b.reviews({ language: "fr" }).items;
    expect(fr.every((i) => i.language === "fr")).toBe(true);
    expect(() => b.decide(fr[0].id, "reject", "  ")).toThrow(/reason/);
    const d = b.decide(fr[0].id, "reject", "Wrong amount");
    expect(d.status).toBe("rejected");
    expect(b.reviews({ status: "rejected" }).items.map((i) => i.id)).toEqual([fr[0].id]);
  });

  it("plays a new run forward over time, then adds it to the queue", () => {
    const { b, advance } = backend();
    const before = b.reviews({}).items.length;
    const { id } = b.createRun(["fr"], "smoke");
    expect(b.run(id)).toMatchObject({ status: "running", done: 0 });
    advance(0.5);
    const mid = b.run(id);
    expect(mid.done).toBeGreaterThan(0);
    expect(mid.done).toBeLessThan(mid.total);
    advance(60);
    const end = b.run(id);
    expect(end.status).toBe("finished");
    expect(end.counts.pass + end.counts.fail + end.counts.unresolved).toBe(end.total);
    expect(b.reviews({}).items.length).toBe(before + end.total);
  });

  it("serves the saved benchmark and marks itself static", () => {
    const { b } = backend();
    expect(b.meta().static).toBe(true);
    expect(b.benchmark()).toEqual(data.benchmark);
  });

  it("keys inputs on language, force flag and exact text", () => {
    const inp: EvalInput = { language: "fr", conversation: [], approved_answer_en: "A", reply: "B " };
    expect(inputKey(inp, false)).toBe(inputKey({ ...inp, reply: "B" }, false));
    expect(inputKey(inp, false)).not.toBe(inputKey(inp, true));
    expect(inputKey(inp, false)).not.toBe(inputKey({ ...inp, language: "zh" }, false));
  });
});
