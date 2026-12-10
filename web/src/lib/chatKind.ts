import type { ChatSessionInfo, FocusKind } from "../api";
import { openGoalPage, openTaskPage } from "./router";

// Which kind of chat at a glance: task and goal chats are about something you can open; the rest are just chat.
export const KIND: Record<FocusKind, { label: string; cls: string }> = {
  task: { label: "Task", cls: "text-s-planned bg-s-planned/15" },
  new_task: { label: "New task", cls: "text-s-planned bg-s-planned/15" },
  goal: { label: "Goal", cls: "text-goal bg-goal/15" },
  day: { label: "Day plan", cls: "text-s-paused bg-s-paused/15" },
  plan: { label: "Plan", cls: "text-s-paused bg-s-paused/15" },
  general: { label: "Chat", cls: "text-muted bg-hover" },
};

/** "Open task" / "Open goal" for a chat about one, else null. */
export function openFocus(s: Pick<ChatSessionInfo, "focus_kind" | "focus_id" | "focus_slug">): { label: string; go: () => void } | null {
  if (s.focus_kind === "task" && s.focus_id) return { label: "Open task", go: () => openTaskPage(s.focus_id!) };
  if (s.focus_kind === "goal" && s.focus_slug) return { label: "Open goal", go: () => openGoalPage(s.focus_slug!) };
  return null;
}
