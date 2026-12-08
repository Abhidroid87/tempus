import { useEffect, useState } from "react";

// Hash routes (#/today/2026-12-08, #/calendar, ...): bookmarkable, and FastAPI only serves index.html.
export type View = "today" | "calendar" | "plans" | "goals" | "analytics" | "graph";
export const VIEWS: View[] = ["today", "calendar", "plans", "goals", "analytics", "graph"];

export const isoDay = (d: Date) => d.toLocaleDateString("en-CA");
export const addDays = (day: string, n: number) => {
  const d = new Date(`${day}T12:00:00`);
  d.setDate(d.getDate() + n);
  return isoDay(d);
};

function parse(): { view: View; day: string } {
  const [, v, day] = location.hash.replace(/^#\/?/, "/").split("/");
  return { view: VIEWS.includes(v as View) ? (v as View) : "today", day: /^\d{4}-\d{2}-\d{2}$/.test(day ?? "") ? day : isoDay(new Date()) };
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
