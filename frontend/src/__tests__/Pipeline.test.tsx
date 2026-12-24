import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { PipelineResult } from "../api/types";
import PipelinePage, { SAMPLES } from "../pages/Pipeline";

const result = (llm: boolean): PipelineResult => ({
  input: SAMPLES[1].input,
  tiers: [
    { tier: "rules", status: "ok", latency_ms: 1, cost_usd: 0, data: {}, error: null,
      findings: [{ check: "numbers", severity: "error", message: "Expected money 3000, found 300", error_type: "wrong_number", dimension: "content", expected: null, found: null }] },
    { tier: "jev", status: "ok", latency_ms: 1, cost_usd: 0, findings: [], data: { p_same_meaning: 0.2 }, error: null },
    ...(llm ? [{ tier: "llm", status: "failed" as const, latency_ms: 1, cost_usd: 0, findings: [], data: {}, error: "API down" }] : []),
  ],
  route: llm ? "llm" : "fail", route_reason: "rule check found an error",
  recommendation: llm ? "unresolved" : "fail", dimensions: { content: "fail", context: "pass", ux: "pass" },
  error_type: "wrong_number", llm_reason: null, suggested_fix: null, latency_ms: 3, cost_usd: 0, mock: true,
});

let bodies: Record<string, unknown>[];
beforeEach(() => {
  bodies = [];
  // Reduced motion reveals every stage at once, so the test needs no timers.
  vi.stubGlobal("matchMedia", (q: string) => ({ matches: q.includes("reduce"), addEventListener() {}, removeEventListener() {} }));
  vi.stubGlobal("fetch", vi.fn(async (_url: string, init?: RequestInit) => {
    const body = JSON.parse(String(init?.body));
    bodies.push(body);
    return new Response(JSON.stringify(result(body.force_llm)), { status: 200 });
  }));
});
afterEach(() => vi.unstubAllGlobals());

describe("Pipeline", () => {
  it("runs the chosen sample and shows every stage", async () => {
    render(<MemoryRouter><PipelinePage /></MemoryRouter>);
    fireEvent.click(screen.getByRole("radio", { name: /Wrong amount/ }));
    fireEvent.click(screen.getByRole("button", { name: "Run pipeline" }));
    expect(await screen.findByText("Confident → auto-fail")).toBeInTheDocument();
    expect(bodies[0]).toMatchObject({ reply: SAMPLES[1].input.reply, force_llm: false, store: false });
    expect(screen.getByText(/Skipped: Jev was confident/)).toBeInTheDocument();
    expect(screen.getByText("Expected money 3000, found 300")).toBeInTheDocument();
  });

  it("shows a failed LLM call as a failure, never a pass", async () => {
    render(<MemoryRouter><PipelinePage /></MemoryRouter>);
    fireEvent.click(screen.getByLabelText("Always call the LLM judge"));
    fireEvent.click(screen.getByRole("button", { name: "Run pipeline" }));
    expect(await screen.findByText("API down")).toBeInTheDocument();
    expect(screen.getAllByText("Unsure").length).toBeGreaterThan(0);
    expect(bodies[0]).toMatchObject({ force_llm: true });
  });
});
