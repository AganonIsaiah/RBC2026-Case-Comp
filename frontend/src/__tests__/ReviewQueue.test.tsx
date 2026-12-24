import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { PipelineResult, ReviewDetail, ReviewSummary } from "../api/types";
import ReviewQueuePage from "../pages/ReviewQueue";

const result = (reply: string): PipelineResult => ({
  input: { language: "fr", conversation: [], approved_answer_en: "Limit is $3,000.", reply },
  tiers: [{ tier: "rules", status: "ok", latency_ms: 2, cost_usd: 0, findings: [], data: {}, error: null }],
  route: "fail",
  route_reason: "Rules found an error.",
  recommendation: "fail",
  dimensions: { content: "fail", context: "pass", ux: "pass" },
  error_type: "wrong_number",
  llm_reason: null,
  suggested_fix: null,
  latency_ms: 2,
  cost_usd: 0,
  mock: true,
});

const items: ReviewSummary[] = [1, 2].map((id) => ({
  id, run_id: "r1", created_at: 0, language: "fr", source_id: "s", recommendation: "fail", route: "fail",
  error_type: "wrong_number", status: "pending", reply_preview: `Réponse ${id}`, mock: true,
}));
const detail = (id: number): ReviewDetail => ({ id, run_id: "r1", status: "pending", result: result(`Réponse ${id}`), decisions: [] });

let posts: { url: string; body: unknown }[];

beforeEach(() => {
  posts = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const json = (b: unknown, status = 200) => new Response(JSON.stringify(b), { status });
    if (init?.method === "POST") {
      posts.push({ url, body: JSON.parse(String(init.body)) });
      const id = Number(url.split("/")[3]);
      return json({ ...detail(id), status: "approved" });
    }
    if (url.startsWith("/api/reviews?")) return json({ items });
    const m = url.match(/^\/api\/reviews\/(\d+)$/);
    if (m) return json(detail(Number(m[1])));
    return json({}, 404);
  }));
});
afterEach(() => vi.unstubAllGlobals());

const renderPage = () => render(<MemoryRouter initialEntries={["/review"]}><ReviewQueuePage /></MemoryRouter>);

describe("ReviewQueue", () => {
  it("shows the first item and moves with J", async () => {
    renderPage();
    expect(await screen.findByText("Bot reply · French")).toBeInTheDocument();
    const detail = () => screen.getByRole("form", { name: "Human decision" }).closest("section")!;
    expect(within(detail()).getByText("#1")).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "j" });
    await waitFor(() => expect(within(detail()).getByText("#2")).toBeInTheDocument());
  });

  it("R with no reason focuses the reason field and sends nothing", async () => {
    renderPage();
    await screen.findByText("Bot reply · French");
    fireEvent.keyDown(window, { key: "r" });
    await waitFor(() => expect(screen.getByLabelText("Reason (required to reject)")).toHaveFocus());
    expect(screen.getByText("Add a reason before rejecting.")).toBeInTheDocument();
    expect(posts).toHaveLength(0);
  });

  it("typing A inside the reason field does not approve", async () => {
    renderPage();
    await screen.findByText("Bot reply · French");
    const box = screen.getByLabelText("Reason (required to reject)");
    fireEvent.keyDown(box, { key: "a" });
    expect(posts).toHaveLength(0);
  });

  it("A approves the current item", async () => {
    renderPage();
    await screen.findByText("Bot reply · French");
    fireEvent.keyDown(window, { key: "a" });
    await waitFor(() => expect(posts).toHaveLength(1));
    expect(posts[0].url).toBe("/api/reviews/1/decision");
    expect(posts[0].body).toMatchObject({ decision: "approve" });
  });
});
