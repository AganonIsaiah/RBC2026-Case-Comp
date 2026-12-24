import { describe, expect, it } from "vitest";
import { queueAction, step } from "../components/keyboard";
import { parseConversation } from "../pages/TryIt";

const ev = (key: string, target: Partial<HTMLElement> = { tagName: "BODY" }, mods = {}) =>
  ({ key, ctrlKey: false, metaKey: false, altKey: false, target, ...mods }) as unknown as KeyboardEvent;

describe("queueAction", () => {
  it("maps J/K/A/R", () => {
    expect(queueAction(ev("j"))).toBe("next");
    expect(queueAction(ev("K"))).toBe("prev");
    expect(queueAction(ev("a"))).toBe("approve");
    expect(queueAction(ev("r"))).toBe("reject");
    expect(queueAction(ev("x"))).toBeNull();
  });
  it("ignores keys typed into fields or with modifiers", () => {
    expect(queueAction(ev("a", { tagName: "TEXTAREA" }))).toBeNull();
    expect(queueAction(ev("j", { tagName: "INPUT" }))).toBeNull();
    expect(queueAction(ev("r", { tagName: "BODY" }, { metaKey: true }))).toBeNull();
  });
});

describe("step", () => {
  it("clamps at both ends", () => {
    expect(step(0, 3, "prev")).toBe(0);
    expect(step(2, 3, "next")).toBe(2);
    expect(step(1, 3, "next")).toBe(2);
    expect(step(-1, 3, "next")).toBe(0);
    expect(step(0, 0, "next")).toBe(-1);
  });
});

describe("parseConversation", () => {
  it("reads role prefixes", () => {
    expect(parseConversation("user: Bonjour\nbot: Allô\n\nplain line")).toEqual([
      { role: "user", text: "Bonjour" },
      { role: "assistant", text: "Allô" },
      { role: "user", text: "plain line" },
    ]);
  });
});
