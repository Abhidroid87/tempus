import { CheckCircle2, MessageCircle } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import type { Block, Task } from "../api";
import { api, hm, mins } from "../api";
import { cn } from "../components/ui";
import { AREAS, AREA_LABEL, areaColor, areaOf } from "../lib/areas";
import { isoDay, openGoalPage, openTaskPage } from "../lib/router";
import { STATUS, type Status, blockStatus, taskStatus, tint } from "../lib/status";

// The time tracker: life-area totals, tasks by status (green in progress, red overdue, …), and the week
// as a grid coloured by status with a "now" line. Every task opens its page (where its chat lives).
const HOUR_PX = 64;

export function TrackerView({ tasks, version }: { tasks: Record<number, Task>; version: number }) {
  const [mode, setMode] = useState<"day" | "week">(() => (window.innerWidth < 768 ? "day" : "week"));
  const [week, setWeek] = useState<Block[]>([]);
  const start = useMemo(() => {
    const d = new Date(); d.setHours(0, 0, 0, 0);
    if (mode === "week") d.setDate(d.getDate() - ((d.getDay() + 6) % 7));
    return d;
  }, [mode]);
  const days = mode === "week" ? 7 : 1;
  useEffect(() => {
    const end = new Date(start); end.setDate(end.getDate() + days);
    api<Block[]>(`/schedule?start=${encodeURIComponent(start.toISOString())}&end=${encodeURIComponent(end.toISOString())}`).then(setWeek).catch(() => undefined);
  }, [start, days, version]);
  const all = Object.values(tasks);
  return (
    <div className="space-y-6">
      <h1 className="font-display text-3xl">Time Tracker</h1>
      <AreaTiles tasks={all} week={week} />
      <Lanes tasks={all} />
      <section className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="font-display text-2xl">Task management</h2>
          <div className="flex gap-1.5">
            {(["day", "week"] as const).map((m) => (
              <button key={m} onClick={() => setMode(m)}
                className={cn("rounded-full px-5 py-2 text-sm capitalize transition", mode === m ? "bg-accent text-white shadow-[0_6px_16px_-8px] shadow-accent" : "bg-paper text-ink/70 shadow-sm hover:text-ink")}>
                {m}
              </button>
            ))}
          </div>
        </div>
        <WeekGrid start={start} days={days} blocks={week} tasks={tasks} />
      </section>
    </div>
  );
}

function AreaTiles({ tasks, week }: { tasks: Task[]; week: Block[] }) {
  const tiles = AREAS.map((a) => {
    const open = tasks.filter((t) => areaOf(t.area) === a && t.status !== "done" && t.status !== "dropped");
    const bs = week.filter((b) => areaOf(b.area) === a && b.kind !== "routine");
    const len = (b: Block) => (new Date(b.end_at).getTime() - new Date(b.start_at).getTime()) / 60000;
    const sum = (st: string) => Math.round(bs.filter((b) => blockStatus(b) === st).reduce((n, b) => n + len(b), 0));
    return { a, open, planned: Math.round(bs.reduce((n, b) => n + len(b), 0)), done: sum("done"), missed: sum("missed") };
  }).filter((x) => x.open.length || x.planned).slice(0, 4);
  if (!tiles.length) return null;
  return (
    <section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
      {tiles.map(({ a, open, planned, done, missed }) => (
        <div key={a} className="tile relative overflow-hidden p-4">
          <span className="absolute inset-x-0 top-0 h-0.5" style={{ background: areaColor(a) }} />
          <p className="flex items-center gap-2 text-sm font-semibold"><span className="h-2 w-2 rounded-full" style={{ background: areaColor(a) }} />{AREA_LABEL[a]}</p>
          <p className="mt-2 text-2xl font-semibold tabular-nums">{mins(done)}<span className="text-sm font-normal text-muted"> / {mins(planned)}</span></p>
          <p className="text-xs text-muted">{open.length} open{missed ? <span style={{ color: STATUS.missed.color }}> · {mins(missed)} missed</span> : null}</p>
          <div className="mt-3 flex h-1.5 overflow-hidden rounded-full bg-hover">
            <div style={{ width: `${planned ? (done / planned) * 100 : 0}%`, background: STATUS.done.color }} />
            <div style={{ width: `${planned ? (missed / planned) * 100 : 0}%`, background: STATUS.missed.color }} />
          </div>
        </div>
      ))}
    </section>
  );
}

function Lanes({ tasks }: { tasks: Task[] }) {
  const now = new Date();
  const lanes: { st: Status; title: string; list: Task[] }[] = [
    { st: "planned", title: "To do", list: tasks.filter((t) => ["pending", "scheduled"].includes(t.status) && taskStatus(t, now) !== "missed") },
    { st: "progress", title: "In progress", list: tasks.filter((t) => t.status === "in_progress") },
    { st: "missed", title: "Overdue", list: tasks.filter((t) => !["done", "dropped", "in_progress"].includes(t.status) && taskStatus(t, now) === "missed") },
    { st: "paused", title: "Paused", list: tasks.filter((t) => t.status === "paused") },
    { st: "done", title: "Done", list: tasks.filter((t) => t.status === "done").slice(-8) },
  ];
  const [all, setAll] = useState<Record<string, boolean>>({});
  return (
    <section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
      {lanes.map((l) => {
        const c = STATUS[l.st].color;
        const list = all[l.title] ? l.list : l.list.slice(0, 6);
        return (
          <div key={l.title} className="tile flex flex-col p-4" style={{ borderTop: `2px solid ${c}` }}>
            <p className="mb-3 flex items-center gap-2 text-sm font-semibold">
              <span className={cn("h-2 w-2 rounded-full", l.st === "progress" && "animate-pulse")} style={{ background: c }} />
              {l.title}<span className="ml-auto rounded-full px-2 py-0.5 text-xs tabular-nums" style={{ background: tint(l.st, 22), color: c }}>{l.list.length}</span>
            </p>
            {l.list.length === 0 && <p className="text-sm text-muted">Nothing here.</p>}
            <ul className="space-y-1">
              {list.map((t) => (
                <li key={t.id}>
                  <button onClick={() => openTaskPage(t.id)} className="group flex w-full items-center gap-2 rounded-lg px-1.5 py-1.5 text-left hover:bg-hover">
                    <span className="h-4 w-1 shrink-0 rounded-full" style={{ background: areaColor(t.area) }} />
                    <span className={cn("min-w-0 flex-1 truncate text-sm", l.st === "done" && "text-muted line-through decoration-1")}>{t.title}</span>
                    {l.st === "done" ? <CheckCircle2 size={15} style={{ color: c }} className="shrink-0" />
                      : <MessageCircle size={14} className="shrink-0 text-muted opacity-0 transition group-hover:opacity-100" />}
                  </button>
                </li>
              ))}
            </ul>
            {l.list.length > 6 && (
              <button onClick={() => setAll((x) => ({ ...x, [l.title]: !x[l.title] }))} className="mt-2 text-left text-xs text-muted hover:text-ink">
                {all[l.title] ? "Show less" : `Show all ${l.list.length}`}
              </button>
            )}
          </div>
        );
      })}
    </section>
  );
}

type Placed = { b: Block; top: number; h: number; lane: number; lanes: number };

// Items that overlap share the width side by side instead of covering each other.
function layoutDay(list: Block[], first: number, px: number): Placed[] {
  const items = [...list].sort((x, y) => +new Date(x.start_at) - +new Date(y.start_at));
  const out: Placed[] = [];
  let group: Placed[] = [];
  let groupEnd = -1;
  const ends: number[] = [];
  const flush = () => { const n = Math.max(1, ...group.map((g) => g.lane + 1)); group.forEach((g) => { g.lanes = n; }); group = []; ends.length = 0; };
  for (const b of items) {
    const s = new Date(b.start_at), e = new Date(b.end_at);
    const sh = s.getHours() + s.getMinutes() / 60;
    const eh = e.getDate() !== s.getDate() ? 24 : e.getHours() + e.getMinutes() / 60; // past midnight: to the end of the day
    if (sh >= groupEnd) flush();
    let lane = ends.findIndex((x) => x <= sh);
    if (lane < 0) { lane = ends.length; ends.push(eh); } else ends[lane] = eh;
    const p: Placed = { b, top: (sh - first) * px, h: Math.max(22, (eh - sh) * px - 3), lane, lanes: 1 };
    group.push(p); out.push(p);
    groupEnd = Math.max(groupEnd, eh);
  }
  flush();
  return out;
}

function useViewportHeight() {
  const [h, setH] = useState(() => window.innerHeight);
  useEffect(() => { const f = () => setH(window.innerHeight); window.addEventListener("resize", f); return () => window.removeEventListener("resize", f); }, []);
  return h;
}

// The week (or day) at a glance: every hour that has something in it, sized to fit the window
// (no sideways scrolling), overlapping items side by side, a line at the current time.
function WeekGrid({ start, days, blocks, tasks }: { start: Date; days: number; blocks: Block[]; tasks: Record<number, Task> }) {
  const shown = blocks.filter((b) => b.kind !== "routine");
  const starts = shown.map((b) => { const d = new Date(b.start_at); return d.getHours() + d.getMinutes() / 60; });
  const endsAt = shown.map((b) => { const s = new Date(b.start_at), e = new Date(b.end_at); return e.getDate() !== s.getDate() ? 24 : e.getHours() + e.getMinutes() / 60; });
  const first = Math.max(0, Math.floor(Math.min(8, ...starts)));
  const last = Math.min(24, Math.ceil(Math.max(18, ...endsAt)));
  const vh = useViewportHeight();
  const px = Math.max(30, Math.min(HOUR_PX, (vh - 250) / (last - first)));
  const cols = Array.from({ length: days }, (_, i) => { const d = new Date(start); d.setDate(d.getDate() + i); return d; });
  const [now, setNow] = useState(new Date());
  useEffect(() => { const id = setInterval(() => setNow(new Date()), 60_000); return () => clearInterval(id); }, []);
  const nowTop = (now.getHours() + now.getMinutes() / 60 - first) * px;
  const todayIdx = cols.findIndex((d) => isoDay(d) === isoDay(now));
  const height = (last - first) * px;
  return (
    <div className="tile p-3 sm:p-4">
      <div style={{ display: "grid", gridTemplateColumns: `44px repeat(${days}, minmax(0, 1fr))` }}>
        <div />
        {cols.map((d, i) => (
          <div key={i} className={cn("truncate pb-2 text-center", i === todayIdx && "rounded-t-2xl bg-wash pt-1.5")}>
            <p className={cn("truncate text-sm", i === todayIdx ? "font-semibold" : "text-muted")}>
              {d.toLocaleDateString([], { weekday: days > 1 ? "short" : "long" })}
            </p>
            <p className="text-xs text-muted">{d.toLocaleDateString([], { day: "2-digit", month: "2-digit" })}</p>
          </div>
        ))}
        <div className="relative" style={{ height }}>
          {Array.from({ length: last - first }, (_, i) => (
            <span key={i} className="absolute right-2 -translate-y-2 text-[11px] tabular-nums text-muted" style={{ top: i * px }}>{String(first + i).padStart(2, "0")}:00</span>
          ))}
        </div>
        {cols.map((d, ci) => (
          <div key={ci} className={cn("relative border-l border-line/50", ci === todayIdx && "bg-wash")} style={{ height }}>
            {Array.from({ length: last - first }, (_, i) => <div key={i} className="absolute inset-x-0 border-t border-line/40" style={{ top: i * px }} />)}
            {layoutDay(shown.filter((b) => isoDay(new Date(b.start_at)) === isoDay(d)), first, px).map(({ b, top, h, lane, lanes }) => {
              const area = areaOf(b.area);
              const t = b.task_id ? tasks[b.task_id] : undefined;
              const steps = t?.checklist ?? [];
              const tight = h < 44;
              const st = blockStatus(b, now);
              return (
                <button key={b.id} onClick={() => (b.task_id ? openTaskPage(b.task_id) : b.goal_slug ? openGoalPage(b.goal_slug) : undefined)}
                  title={`${hm(b.start_at)}–${hm(b.end_at)} ${b.title}`}
                  className={cn("absolute flex flex-col overflow-hidden rounded-lg border-l-[3px] px-2 text-left transition hover:z-10 hover:brightness-125",
                    tight ? "justify-center py-0.5" : "pt-1.5", st === "progress" && "glow-progress", st === "missed" && "glow-missed", st === "done" && "opacity-60")}
                  style={{ top, height: h, left: `calc(${(lane / lanes) * 100}% + 3px)`, width: `calc(${100 / lanes}% - 6px)`,
                    background: tint(st, st === "progress" ? 26 : 18), borderLeftColor: STATUS[st].color }}>
                  {!tight && (
                    <span className="flex items-center gap-1 truncate text-[10px] font-medium" style={{ color: STATUS[st].color }}>
                      <span className="h-1.5 w-1.5 shrink-0 rounded-full" style={{ background: areaColor(area) }} />
                      {hm(b.start_at)} · {st === "planned" ? (b.kind === "goal" ? "goal" : AREA_LABEL[area]) : STATUS[st].label}
                    </span>
                  )}
                  <span className={cn("font-medium leading-snug", tight ? "truncate text-xs" : "line-clamp-2 text-sm")}>{tight ? `${hm(b.start_at)} ${b.title}` : b.title}</span>
                  {steps.length > 0 && h > 70 && (
                    <span className="mt-auto -mx-2 h-1 bg-hover"><span className="block h-full" style={{ background: STATUS[st].color, width: `${(steps.filter((x) => x.done).length / steps.length) * 100}%` }} /></span>
                  )}
                </button>
              );
            })}
            {ci === todayIdx && nowTop >= 0 && nowTop <= height && (
              <div className="pointer-events-none absolute inset-x-0 z-20 flex items-center" style={{ top: nowTop }}>
                <span className="-ml-1.5 h-3 w-3 rounded-full bg-accent" /><span className="h-0.5 flex-1 bg-accent/70" />
              </div>
            )}
          </div>
        ))}
      </div>
      {shown.length === 0 && <p className="pt-2 text-center text-sm text-muted">Nothing planned {days > 1 ? "this week" : "today"} yet.</p>}
    </div>
  );
}
