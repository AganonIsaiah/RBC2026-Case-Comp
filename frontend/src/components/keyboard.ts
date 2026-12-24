export type QueueAction = "next" | "prev" | "approve" | "reject" | null;

/** Map a key press to a queue action, ignoring presses while typing or with modifiers. */
export function queueAction(e: Pick<KeyboardEvent, "key" | "ctrlKey" | "metaKey" | "altKey" | "target">): QueueAction {
  if (e.ctrlKey || e.metaKey || e.altKey) return null;
  const t = e.target as HTMLElement | null;
  if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.isContentEditable)) return null;
  switch (e.key.toLowerCase()) {
    case "j":
      return "next";
    case "k":
      return "prev";
    case "a":
      return "approve";
    case "r":
      return "reject";
    default:
      return null;
  }
}

export function step(index: number, length: number, action: "next" | "prev"): number {
  if (length === 0) return -1;
  if (index < 0) return 0;
  return action === "next" ? Math.min(length - 1, index + 1) : Math.max(0, index - 1);
}
