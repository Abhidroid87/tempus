import { Calendar, CheckCircle2, ChevronLeft, ChevronRight, Coffee, MessageCircle } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import type { Block, Task } from "../api";
import { api, clock12, hm, hourLabel, mins } from "../api";
import { TierBadge, cn } from "../components/ui";
import { AREAS, AREA_LABEL, type Area, areaColor, areaOf } from "../lib/areas";
import { go, isoDay, openGoalPage, openTaskPage } from "../lib/router";
import { STATUS, type Status, blockStatus, taskStatus, tint } from "../lib/status";

const HOUR_PX = 64;

export function TrackerView({ tasks, version }: { tasks: Record<number, Task>; version: number }) {
  const [mode, setMode] = useState<"day" | "week">(() => (window.innerWidth < 768 ? "day" : "week"));
  const [offset, setOffset] = useState(0); // days/weeks offset from current
  const [areaFilter, setAreaFilter] = useState<Area | "all">("all");
  const [showRoutines, setShowRoutines] = useState(false);
  const [week, setWeek] = useState<Block[]>([]);

  const start = useMemo(() => {
    const d = new Date();
    d.setHours(0, 0, 0, 0);
    if (mode === "week") {
      d.setDate(d.getDate() - ((d.getDay() + 6) % 7) + offset * 7);
    } else {
      d.setDate(d.getDate() + offset);
    }
    return d;
  }, [mode, offset]);

  const days = mode === "week" ? 7 : 1;

  useEffect(() => {
    const end = new Date(start);
    end.setDate(end.getDate() + days);
    api<Block[]>(
      `/schedule?start=${encodeURIComponent(start.toISOString())}&end=${encodeURIComponent(end.toISOString())}&include_routine=true`,
    )
      .then(setWeek)
      .catch(() => undefined);
  }, [start, days, version]);

  const all = useMemo(() => Object.values(tasks), [tasks]);
  const filteredTasks = useMemo(
    () => (areaFilter === "all" ? all : all.filter((t) => areaOf(t.area) === areaFilter)),
    [all, areaFilter],
  );
  const filteredBlocks = useMemo(
    () => (areaFilter === "all" ? week : week.filter((b) => b.kind === "routine" || areaOf(b.area) === areaFilter)),
    [week, areaFilter],
  );

  const rangeLabel = useMemo(() => {
    if (days === 1) return start.toLocaleDateString([], { weekday: "long", day: "numeric", month: "short" });
    const end = new Date(start);
    end.setDate(end.getDate() + 6);
    return `${start.toLocaleDateString([], { day: "numeric", month: "short" })} – ${end.toLocaleDateString([], { day: "numeric", month: "short" })}`;
  }, [start, days]);

  return (
    <div className="space-y-6">
      {/* Header */}
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="font-display text-3xl font-semibold tracking-tight">Time Tracker</h1>
          <p className="text-sm text-muted">
            Life-area capacity, task states, and your live {mode} execution grid · {rangeLabel}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center rounded-xl border border-line bg-paper p-0.5">
            <button
              onClick={() => setOffset((o) => o - 1)}
              aria-label="Previous"
              className="rounded-lg p-1.5 text-muted transition hover:bg-hover hover:text-ink"
            >
              <ChevronLeft size={15} />
            </button>
            <button
              onClick={() => setOffset(0)}
              className={cn(
                "flex items-center gap-1 rounded-lg px-2.5 py-1 text-xs font-medium transition",
                offset === 0 ? "text-accent" : "text-muted hover:text-ink",
              )}
            >
              <Calendar size={12} /> {mode === "week" ? "This week" : "Today"}
            </button>
            <button
              onClick={() => setOffset((o) => o + 1)}
              aria-label="Next"
              className="rounded-lg p-1.5 text-muted transition hover:bg-hover hover:text-ink"
            >
              <ChevronRight size={15} />
            </button>
          </div>

          <button
            onClick={() => setShowRoutines((r) => !r)}
            className={cn(
              "flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-medium transition",
              showRoutines ? "border-accent/40 bg-accent-soft text-accent" : "border-line bg-paper text-muted hover:text-ink",
            )}
          >
            <Coffee size={13} /> Routines
          </button>

          <div className="flex rounded-xl border border-line bg-paper p-0.5 text-xs">
            {(["day", "week"] as const).map((m) => (
              <button
                key={m}
                onClick={() => { setMode(m); setOffset(0); }}
                className={cn(
                  "rounded-lg px-3.5 py-1.5 font-medium capitalize transition",
                  mode === m ? "bg-accent text-on-accent shadow-[0_6px_16px_-8px] shadow-accent" : "text-muted hover:text-ink",
                )}
              >
                {m}
              </button>
            ))}
          </div>
        </div>
      </header>

      {/* Life Area Telemetry Tiles (clickable to filter) */}
      <AreaTiles tasks={all} week={week} selected={areaFilter} onSelect={(a) => setAreaFilter((c) => (c === a ? "all" : a))} />

      {/* Status Lanes */}
      <Lanes tasks={filteredTasks} />

      {/* Execution Grid */}
      <section className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <h2 className="font-display text-xl font-semibold">Schedule grid</h2>
            {areaFilter !== "all" && (
              <button
                onClick={() => setAreaFilter("all")}
                className="rounded-full border border-line bg-surface-2 px-2.5 py-0.5 text-[11px] text-muted hover:text-ink"
              >
                Filtered: {AREA_LABEL[areaFilter]} ✕
              </button>
            )}
          </div>
          <span className="text-xs text-muted">Click any block to inspect or chat · click day header for Day view</span>
        </div>
        <WeekGrid start={start} days={days} blocks={filteredBlocks} tasks={tasks} showRoutines={showRoutines} />
      </section>
    </div>
  );
}

function AreaTiles({
  tasks, week, selected, onSelect,
}: {
  tasks: Task[];
  week: Block[];
  selected: Area | "all";
  onSelect: (a: Area) => void;
}) {
  const tiles = AREAS.map((a) => {
    const open = tasks.filter((t) => areaOf(t.area) === a && t.status !== "done" && t.status !== "dropped");
    const bs = week.filter((b) => areaOf(b.area) === a && b.kind !== "routine");
    const len = (b: Block) => (new Date(b.end_at).getTime() - new Date(b.start_at).getTime()) / 60000;
    const sum = (st: string) => Math.round(bs.filter((b) => blockStatus(b) === st).reduce((n, b) => n + len(b), 0));
    const planned = Math.round(bs.reduce((n, b) => n + len(b), 0));
    const done = sum("done");
    const missed = sum("missed");
    const pctDone = planned ? Math.round((done / planned) * 100) : 0;
    return { a, open, planned, done, missed, pctDone };
  })
    .filter((x) => x.open.length || x.planned)
    .slice(0, 6);

  if (!tiles.length) return null;

  return (
    <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
      {tiles.map(({ a, open, planned, done, missed, pctDone }) => {
        const isSel = selected === a;
        const c = areaColor(a);
        return (
          <button
            key={a}
            onClick={() => onSelect(a)}
            className={cn(
              "tile relative overflow-hidden p-4 text-left transition hover:-translate-y-0.5",
              isSel && "ring-2 ring-accent",
            )}
          >
            <span className="absolute inset-x-0 top-0 h-[3px]" style={{ background: c }} />
            <div className="flex items-center justify-between gap-2">
              <p className="flex items-center gap-2 text-xs font-semibold">
                <span className="h-2 w-2 rounded-full" style={{ background: c }} />
                {AREA_LABEL[a]}
              </p>
              <span className="font-mono text-[10px] tabular-nums text-muted">{pctDone}%</span>
            </div>
            <p className="mt-2 font-display text-xl font-semibold tabular-nums">
              {mins(done)}
              <span className="text-xs font-normal text-muted"> / {mins(planned)}</span>
            </p>
            <p className="mt-0.5 text-[11px] text-muted">
              {open.length} open
              {missed > 0 && <span style={{ color: STATUS.missed.color }}> · {mins(missed)} missed</span>}
            </p>
            <div className="mt-3 flex h-1.5 overflow-hidden rounded-full bg-hover">
              <div style={{ width: `${planned ? (done / planned) * 100 : 0}%`, background: STATUS.done.color }} />
              <div style={{ width: `${planned ? (missed / planned) * 100 : 0}%`, background: STATUS.missed.color }} />
            </div>
          </button>
        );
      })}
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
            <p className="mb-3 flex items-center gap-2 text-xs font-semibold uppercase tracking-wider">
              <span className={cn("h-2 w-2 rounded-full", l.st === "progress" && "animate-pulse")} style={{ background: c }} />
              {l.title}
              <span
                className="ml-auto rounded-full px-2 py-0.5 font-mono text-[11px] tabular-nums"
                style={{ background: tint(l.st, 20), color: c }}
              >
                {l.list.length}
              </span>
            </p>
            {l.list.length === 0 && <p className="text-xs text-muted">Nothing here.</p>}
            <ul className="space-y-1.5">
              {list.map((t) => (
                <li key={t.id}>
                  <button
                    onClick={() => openTaskPage(t.id)}
                    className="group flex w-full items-center gap-2 rounded-xl border border-line/50 bg-surface-2/50 px-2.5 py-2 text-left transition hover:border-accent/40 hover:bg-hover"
                  >
                    <span className="h-5 w-1 shrink-0 rounded-full" style={{ background: areaColor(t.area) }} />
                    <span className="min-w-0 flex-1">
                      <span className={cn("block truncate text-xs font-medium", l.st === "done" && "text-muted line-through decoration-1")}>
                        {t.title}
                      </span>
                      <span className="block text-[10px] tabular-nums text-muted">
                        {mins(t.remaining_min)} left
                        {t.checklist?.length ? ` · ${t.checklist.filter((x) => x.done).length}/${t.checklist.length} steps` : ""}
                      </span>
                    </span>
                    <TierBadge tier={t.tier} />
                    {l.st === "done" ? (
                      <CheckCircle2 size={14} style={{ color: c }} className="shrink-0" />
                    ) : (
                      <MessageCircle size={13} className="shrink-0 text-muted opacity-0 transition group-hover:opacity-100" />
                    )}
                  </button>
                </li>
              ))}
            </ul>
            {l.list.length > 6 && (
              <button
                onClick={() => setAll((x) => ({ ...x, [l.title]: !x[l.title] }))}
                className="mt-2 text-left text-xs text-muted hover:text-ink"
              >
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

function layoutDay(list: Block[], first: number, px: number): Placed[] {
  const items = [...list].sort((x, y) => +new Date(x.start_at) - +new Date(y.start_at));
  const out: Placed[] = [];
  let group: Placed[] = [];
  let groupEnd = -1;
  const ends: number[] = [];
  const flush = () => {
    const n = Math.max(1, ...group.map((g) => g.lane + 1));
    group.forEach((g) => { g.lanes = n; });
    group = [];
    ends.length = 0;
  };
  for (const b of items) {
    const s = new Date(b.start_at);
    const e = new Date(b.end_at);
    const sh = s.getHours() + s.getMinutes() / 60;
    const eh = e.getDate() !== s.getDate() ? 24 : e.getHours() + e.getMinutes() / 60;
    if (sh >= groupEnd) flush();
    let lane = ends.findIndex((x) => x <= sh);
    if (lane < 0) {
      lane = ends.length;
      ends.push(eh);
    } else {
      ends[lane] = eh;
    }
    const p: Placed = { b, top: (sh - first) * px, h: Math.max(24, (eh - sh) * px - 3), lane, lanes: 1 };
    group.push(p);
    out.push(p);
    groupEnd = Math.max(groupEnd, eh);
  }
  flush();
  return out;
}

function useViewportHeight() {
  const [h, setH] = useState(() => window.innerHeight);
  useEffect(() => {
    const f = () => setH(window.innerHeight);
    window.addEventListener("resize", f);
    return () => { window.removeEventListener("resize", f); };
  }, []);
  return h;
}

function WeekGrid({
  start, days, blocks, tasks, showRoutines,
}: {
  start: Date;
  days: number;
  blocks: Block[];
  tasks: Record<number, Task>;
  showRoutines: boolean;
}) {
  const shown = blocks.filter((b) => b.kind !== "routine" && b.status !== "superseded");
  const routines = showRoutines ? blocks.filter((b) => b.kind === "routine" && b.status !== "superseded") : [];
  const starts = shown.map((b) => { const d = new Date(b.start_at); return d.getHours() + d.getMinutes() / 60; });
  const endsAt = shown.map((b) => {
    const s = new Date(b.start_at);
    const e = new Date(b.end_at);
    return e.getDate() !== s.getDate() ? 24 : e.getHours() + e.getMinutes() / 60;
  });
  const first = Math.max(0, Math.floor(Math.min(8, ...starts)));
  const last = Math.min(24, Math.ceil(Math.max(18, ...endsAt)));
  const vh = useViewportHeight();
  const px = Math.max(34, Math.min(HOUR_PX, (vh - 240) / Math.max(1, last - first)));
  const cols = Array.from({ length: days }, (_, i) => {
    const d = new Date(start);
    d.setDate(d.getDate() + i);
    return d;
  });
  const [now, setNow] = useState(new Date());
  useEffect(() => {
    const id = setInterval(() => setNow(new Date()), 60_000);
    return () => { clearInterval(id); };
  }, []);
  const nowTop = (now.getHours() + now.getMinutes() / 60 - first) * px;
  const todayIdx = cols.findIndex((d) => isoDay(d) === isoDay(now));
  const height = (last - first) * px;
  const nowStr = clock12(now);

  return (
    <div className="tile p-3 sm:p-4">
      <div style={{ display: "grid", gridTemplateColumns: `48px repeat(${days}, minmax(0, 1fr))` }}>
        <div />
        {cols.map((d, i) => {
          const iso = isoDay(d);
          return (
            <button
              key={i}
              onClick={() => go("today", iso)}
              className={cn(
                "truncate pb-2 text-center transition hover:text-accent",
                i === todayIdx && "rounded-t-2xl bg-surface-2/80 pt-1.5",
              )}
            >
              <p className={cn("truncate text-xs", i === todayIdx ? "font-semibold text-accent" : "text-muted")}>
                {d.toLocaleDateString([], { weekday: days > 1 ? "short" : "long" })}
              </p>
              <p className="font-mono text-[11px] text-muted">{d.toLocaleDateString([], { day: "2-digit", month: "2-digit" })}</p>
            </button>
          );
        })}

        <div className="relative" style={{ height }}>
          {Array.from({ length: last - first }, (_, i) => (
            <span key={i} className="absolute right-2 -translate-y-2 font-mono text-[10.5px] tabular-nums text-muted" style={{ top: i * px }}>
              {hourLabel(first + i)}
            </span>
          ))}
        </div>

        {cols.map((d, ci) => (
          <div key={ci} className={cn("relative border-l border-line/60", ci === todayIdx && "bg-surface-2/40")} style={{ height }}>
            {Array.from({ length: last - first }, (_, i) => (
              <div key={i} className="absolute inset-x-0 border-t border-line/40" style={{ top: i * px }} />
            ))}

            {routines
              .filter((b) => isoDay(new Date(b.start_at)) === isoDay(d))
              .map((b) => {
                const s = new Date(b.start_at);
                const e = new Date(b.end_at);
                const sh = s.getHours() + s.getMinutes() / 60;
                const eh = e.getDate() !== s.getDate() ? 24 : e.getHours() + e.getMinutes() / 60;
                return (
                  <div
                    key={`r-${b.id}`}
                    className="pointer-events-none absolute inset-x-1 rounded-lg border border-dashed border-line/70 bg-routine/35 px-1.5 py-0.5 text-[10px] text-muted"
                    style={{ top: (sh - first) * px, height: Math.max(18, (eh - sh) * px - 2) }}
                  >
                    <span className="truncate">{b.title}</span>
                  </div>
                );
              })}

            {layoutDay(shown.filter((b) => isoDay(new Date(b.start_at)) === isoDay(d)), first, px).map(({ b, top, h, lane, lanes }) => {
              const area = areaOf(b.area);
              const t = b.task_id ? tasks[b.task_id] : undefined;
              const steps = t?.checklist ?? [];
              const tight = h < 44;
              const st = blockStatus(b, now);
              return (
                <button
                  key={b.id}
                  onClick={() => (b.task_id ? openTaskPage(b.task_id) : b.goal_slug ? openGoalPage(b.goal_slug) : undefined)}
                  title={`${hm(b.start_at)}–${hm(b.end_at)} ${b.title}`}
                  className={cn(
                    "absolute flex flex-col overflow-hidden rounded-xl border border-l-[3px] px-2 text-left transition hover:z-10 hover:brightness-125",
                    tight ? "justify-center py-0.5" : "pt-1.5",
                    st === "progress" && "glow-progress",
                    st === "missed" && "glow-missed",
                    st === "done" && "opacity-60",
                  )}
                  style={{
                    top,
                    height: h,
                    left: `calc(${(lane / lanes) * 100}% + 3px)`,
                    width: `calc(${100 / lanes}% - 6px)`,
                    background: tint(st, st === "progress" ? 24 : 16),
                    borderColor: `color-mix(in srgb, ${STATUS[st].color} 35%, var(--color-line))`,
                    borderLeftColor: STATUS[st].color,
                  }}
                >
                  {!tight && (
                    <span className="flex items-center gap-1 truncate text-[10px] font-medium" style={{ color: STATUS[st].color }}>
                      <span className="h-1.5 w-1.5 shrink-0 rounded-full" style={{ background: areaColor(area) }} />
                      {hm(b.start_at)} · {st === "planned" ? (b.kind === "goal" ? "Goal" : AREA_LABEL[area]) : STATUS[st].label}
                    </span>
                  )}
                  <span className={cn("font-medium leading-snug text-ink", tight ? "truncate text-xs" : "line-clamp-2 text-xs")}>
                    {tight ? `${hm(b.start_at)} ${b.title}` : b.title}
                  </span>
                  {steps.length > 0 && h > 70 && (
                    <span className="mt-auto -mx-2 h-1 bg-hover">
                      <span className="block h-full" style={{ background: STATUS[st].color, width: `${(steps.filter((x) => x.done).length / steps.length) * 100}%` }} />
                    </span>
                  )}
                </button>
              );
            })}

            {ci === todayIdx && nowTop >= 0 && nowTop <= height && (
              <div className="pointer-events-none absolute inset-x-0 z-20 flex items-center" style={{ top: nowTop }}>
                <span className="-ml-1.5 rounded bg-accent px-1 py-0.5 font-mono text-[9px] font-bold text-on-accent shadow-sm">
                  {nowStr}
                </span>
                <span className="h-[1.5px] flex-1 bg-accent/80" />
              </div>
            )}
          </div>
        ))}
      </div>
      {shown.length === 0 && (
        <p className="pt-3 text-center text-sm text-muted">Nothing planned {days > 1 ? "this week" : "today"} yet.</p>
      )}
    </div>
  );
}
