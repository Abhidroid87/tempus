import { useEffect, useState } from "react";

// Hash routes (#/today/2026-12-08, #/calendar, ...): bookmarkable, and FastAPI only serves index.html.
export type View = "today" | "tracker" | "chat" | "tasks" | "calendar" | "plans" | "goals" | "analytics" | "memory" | "playbook" | "task" | "goal";
export const VIEWS: View[] = ["today", "tracker", "chat", "tasks", "calendar", "plans", "goals", "playbook", "analytics", "memory"];

export const isoDay = (d: Date) => d.toLocaleDateString("en-CA");
export const addDays = (day: string, n: number) => {
  const d = new Date(`${day}T12:00:00`);
  d.setDate(d.getDate() + n);
  return isoDay(d);
};

function parse(): { view: View; day: string; taskId: number | null; goalSlug: string | null } {
  const [, v, arg] = location.hash.replace(/^#\/?/, "/").split("/");
  if (v === "task" && /^\d+$/.test(arg ?? "")) return { view: "task", day: isoDay(new Date()), taskId: Number(arg), goalSlug: null };
  if (v === "goal" && arg) return { view: "goal", day: isoDay(new Date()), taskId: null, goalSlug: decodeURIComponent(arg) };
  return { view: VIEWS.includes(v as View) ? (v as View) : "today", day: /^\d{4}-\d{2}-\d{2}$/.test(arg ?? "") ? arg : isoDay(new Date()), taskId: null, goalSlug: null };
}

export function useRoute() {
  const [r, setR] = useState(parse);
  useEffect(() => {
    const on = () => setR(parse());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return r;
}

export const go = (view: View, day?: string) => { location.hash = `/${view}${day ? `/${day}` : ""}`; };
export const openTaskPage = (id: number) => { location.hash = `/task/${id}`; };
export const openGoalPage = (slug: string) => { location.hash = `/goal/${encodeURIComponent(slug)}`; };
