import type { LucideIcon } from "lucide-react";
import { CircleHelp, Compass, Footprints, Lightbulb, Sparkles, Timer } from "lucide-react";
import { hm } from "../api";

export interface Idea { title: string; minutes: number; why?: string; source?: string }
export interface Nudge {
  id: number; kind: "avoidance" | "drift" | "freetime" | "coach" | "checkin" | "why"; task_id: number | null; block_id?: number | null; message: string;
  evidence: string; suggestions?: Idea[]; gap_start?: string | null; gap_end?: string | null;
}

const ICON: Record<Nudge["kind"], LucideIcon> = { freetime: Sparkles, coach: Compass, checkin: Timer, avoidance: Lightbulb, drift: Footprints, why: CircleHelp };

/** One-tap answers to "why didn't it happen?" (and "Not ready"): the model reads them (services/whys.py). */
export const WHY_REASONS: [string, string][] = [
  ["tired", "Too tired"], ["busy", "Something came up"], ["not_now", "Not important now"], ["blocked", "I'm stuck"], ["forgot", "I forgot"],
];
export const nudgeIcon = (n: Nudge) => ICON[n.kind] ?? Sparkles;
export const isOffer = (n: Nudge) => n.kind === "freetime" || n.kind === "coach" || n.kind === "checkin";

const span = (n: Nudge) => {
  if (!n.gap_start || !n.gap_end) return "";
  const m = Math.round((+new Date(n.gap_end) - +new Date(n.gap_start)) / 60000);
  return `${hm(n.gap_start)}–${hm(n.gap_end)} · ${m >= 60 ? `${Math.floor(m / 60)}h${m % 60 ? ` ${m % 60}m` : ""}` : `${m} min`}`;
};

// Short, notification-style wording: a title you can read at a glance, one line of body.
export function nudgeTitle(n: Nudge): string {
  if (n.kind === "freetime") return `Free ${span(n)}`;
  if (n.kind === "checkin") return "What are you doing now?";
  if (n.kind === "coach") return "Tempus suggests";
  if (n.kind === "avoidance") return "This one keeps sliding";
  if (n.kind === "why") return n.message;
  return "Quick check-in";
}

export function nudgeBody(n: Nudge): string {
  if (n.kind === "why") return `It was ${n.evidence}. Tell Tempus what got in the way and it plans around it.`;
  if (n.kind === "freetime") return n.suggestions?.length ? "A few good uses for it:" : "Nothing planned. Want to use it?";
  if (n.kind === "checkin") return `Nothing's planned${n.gap_end ? ` until ${hm(n.gap_end)}` : ""}.`;
  return n.message;
}

// For the system notification: title plus one compact line.
export function nudgeDesktop(n: Nudge): { title: string; body: string } {
  const ideas = (n.suggestions ?? []).slice(0, 3).map((i) => `${i.title} (${i.minutes} min)`).join(" · ");
  if (n.kind === "freetime") return { title: nudgeTitle(n), body: ideas ? `Ideas: ${ideas}` : "Nothing planned. Want to use it?" };
  if (n.kind === "checkin") return { title: nudgeTitle(n), body: nudgeBody(n) + (ideas ? ` Ideas: ${ideas}` : "") };
  return { title: nudgeTitle(n), body: n.message };
}
