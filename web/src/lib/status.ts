// One meaning per colour, everywhere: green = in progress, cyan = planned, red = missed / overdue,
// amber = paused, dim green = done. Colours are CSS tokens (--color-s-*) so both themes stay in sync.
export type Status = "progress" | "planned" | "done" | "missed" | "paused";

export const STATUS: Record<Status, { label: string; color: string }> = {
  progress: { label: "In progress", color: "var(--color-s-progress)" },
  planned: { label: "Planned", color: "var(--color-s-planned)" },
  done: { label: "Done", color: "var(--color-s-done)" },
  missed: { label: "Missed", color: "var(--color-s-missed)" },
  paused: { label: "Paused", color: "var(--color-s-paused)" },
};

export function blockStatus(b: { status: string; end_at: string }, now = new Date()): Status {
  if (b.status === "active") return "progress";
  if (b.status === "done") return "done";
  if (b.status === "paused") return "paused";
  if (b.status === "missed" || (b.status === "planned" && new Date(b.end_at) < now)) return "missed";
  return "planned";
}

export function taskStatus(t: { status: string; deadline?: string | null }, now = new Date()): Status {
  if (t.status === "in_progress") return "progress";
  if (t.status === "paused") return "paused";
  if (t.status === "done") return "done";
  if (t.deadline && new Date(t.deadline) < now) return "missed";
  return "planned";
}

/** A surface tinted with the status colour (readable text stays the normal ink colour). */
export const tint = (s: Status, pct = 14) => `color-mix(in srgb, ${STATUS[s].color} ${pct}%, var(--color-paper))`;
