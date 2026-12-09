import { CheckCircle2, ListChecks, MessageCircle, Pause, Star } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import type { Block, Task } from "../api";
import { api, hm, mins } from "../api";
import { cn } from "../components/ui";
import { AREAS, AREA_LABEL, areaColor, areaOf, type Area } from "../lib/areas";
import { isoDay, openGoalPage, openTaskPage } from "../lib/router";

// The time tracker (owner's reference): vivid tiles per life area, tasks by status, and the week as a
// grid of colourful blocks with a "now" line. Every task opens its page (where its chat lives).
const GRAD: Record<Area, string> = {
  work: "from-[#8aa3ff] to-[#3e63dd]", learning: "from-[#ffd27a] to-[#f0a20a]", health: "from-[#7fe0b0] to-[#2f9e6e]",
  home: "from-[#ffb199] to-[#ef6f52]", money: "from-[#7fe6e0] to-[#12a3a3]", people: "from-[#ff9fd4] to-[#d9488f]",
  other: "from-[#c7cbe0] to-[#9aa1c0]",
};
const HOUR_PX = 64;

export function TrackerView({ tasks, version }: { tasks: Record<number, Task>; version: number }) {
  const [mode, setMode] = useState<"day" | "week">("week");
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
    const planned = bs.reduce((n, b) => n + (new Date(b.end_at).getTime() - new Date(b.start_at).getTime()) / 60000, 0);
    const done = bs.filter((b) => b.status === "done").reduce((n, b) => n + (new Date(b.end_at).getTime() - new Date(b.start_at).getTime()) / 60000, 0);
    return { a, open, planned: Math.round(planned), done: Math.round(done) };
  }).filter((x) => x.open.length || x.planned).slice(0, 4);
  if (!tiles.length) return null;
  return (
    <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      {tiles.map(({ a, open, planned, done }) => (
        <div key={a} className={cn("relative overflow-hidden rounded-[22px] bg-gradient-to-br p-4 pb-0 text-white shadow-[0_16px_30px_-18px_rgba(76,52,170,.5)]", GRAD[a])}>
          <div className="flex items-center gap-1.5">
            {open.slice(0, 3).map((t) => (
              <span key={t.id} className="-mr-2 grid h-7 w-7 place-items-center rounded-full border-2 border-white/70 bg-white/25 text-[10px] font-bold">
                {t.title.slice(0, 2).toUpperCase()}
              </span>
            ))}
            {open.length > 3 && <span className="ml-3 grid h-6 min-w-6 place-items-center rounded-full bg-white px-1.5 text-[10px] font-bold text-ink">{open.length}</span>}
          </div>
          <p className="mt-3 text-lg font-semibold">{AREA_LABEL[a]}</p>
          <p className="truncate pb-3 text-sm text-white/85">{open.length} open · {mins(done)} of {mins(planned)} this week</p>
          <div className="-mx-4 h-3 bg-white/30"><div className="h-full bg-white/80" style={{ width: `${planned ? Math.min(100, (done / planned) * 100) : 0}%` }} /></div>
        </div>
      ))}
    </section>
  );
}

function Lanes({ tasks }: { tasks: Task[] }) {
  const lanes: { title: string; icon: React.ReactNode; list: Task[] }[] = [
    { title: "To do", icon: <ListChecks size={15} />, list: tasks.filter((t) => ["pending", "scheduled"].includes(t.status)) },
    { title: "In progress", icon: <Star size={15} className="text-[#f6b93b]" />, list: tasks.filter((t) => t.status === "in_progress") },
    { title: "Paused", icon: <Pause size={15} />, list: tasks.filter((t) => t.status === "paused") },
    { title: "Done", icon: <CheckCircle2 size={15} className="text-[#2fb47c]" />, list: tasks.filter((t) => t.status === "done").slice(-6) },
  ];
  return (
    <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      {lanes.map((l) => (
        <div key={l.title} className="tile flex flex-col p-5">
          <p className="mb-3 flex items-center justify-between text-lg font-semibold">{l.title}<span className="text-muted">{l.icon}</span></p>
          {l.list.length === 0 && <p className="text-sm text-muted">Nothing here.</p>}
          <ul className="space-y-2.5">
            {l.list.slice(0, 4).map((t) => (
              <li key={t.id} className="group flex items-center gap-2.5">
                <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full text-xs font-bold text-white" style={{ background: areaColor(t.area) }}>
                  {AREA_LABEL[areaOf(t.area)].slice(0, 2).toUpperCase()}
                </span>
                <button onClick={() => openTaskPage(t.id)} className={cn("min-w-0 flex-1 truncate text-left text-sm", t.status === "done" && "text-muted")}>{t.title}</button>
                {t.status === "done"
                  ? <CheckCircle2 size={17} className="shrink-0 text-[#2fb47c]" />
                  : <button onClick={() => openTaskPage(t.id)} title="Talk about this task" className="text-muted opacity-0 transition group-hover:opacity-100 hover:text-accent"><MessageCircle size={15} /></button>}
              </li>
            ))}
          </ul>
          {l.list.length > 4 && <p className="mt-3 text-xs text-muted">+{l.list.length - 4} more</p>}
        </div>
      ))}
    </section>
  );
}

function WeekGrid({ start, days, blocks, tasks }: { start: Date; days: number; blocks: Block[]; tasks: Record<number, Task> }) {
  const shown = blocks.filter((b) => b.kind !== "routine");
  const hours = shown.length ? shown.map((b) => new Date(b.start_at).getHours()) : [9];
  const first = Math.max(5, Math.min(...hours, 8));
  const last = Math.min(24, Math.max(...shown.map((b) => new Date(b.end_at).getHours() + 1), 18));
  const cols = Array.from({ length: days }, (_, i) => { const d = new Date(start); d.setDate(d.getDate() + i); return d; });
  const [now, setNow] = useState(new Date());
  useEffect(() => { const id = setInterval(() => setNow(new Date()), 60_000); return () => clearInterval(id); }, []);
  const nowTop = (now.getHours() + now.getMinutes() / 60 - first) * HOUR_PX;
  const todayIdx = cols.findIndex((d) => isoDay(d) === isoDay(now));
  return (
    <div className="tile overflow-x-auto p-4">
      <div className="min-w-[760px]" style={{ display: "grid", gridTemplateColumns: `64px repeat(${days}, minmax(0, 1fr))` }}>
        <div />
        {cols.map((d, i) => (
          <div key={i} className={cn("pb-3 text-center", i === todayIdx && "rounded-t-2xl bg-wash pt-2")}>
            <p className={cn("text-sm", i === todayIdx ? "font-semibold" : "text-muted")}>{d.toLocaleDateString([], { weekday: "long" })}</p>
            <p className="text-xs text-muted">{d.toLocaleDateString([], { day: "2-digit", month: "2-digit" })}</p>
          </div>
        ))}
        <div className="relative" style={{ height: (last - first) * HOUR_PX }}>
          {Array.from({ length: last - first }, (_, i) => (
            <span key={i} className="absolute right-3 -translate-y-2 text-xs tabular-nums text-muted" style={{ top: i * HOUR_PX }}>{String(first + i).padStart(2, "0")}:00</span>
          ))}
        </div>
        {cols.map((d, ci) => (
          <div key={ci} className={cn("relative border-l border-line/50", ci === todayIdx && "bg-wash")} style={{ height: (last - first) * HOUR_PX }}>
            {shown.filter((b) => isoDay(new Date(b.start_at)) === isoDay(d)).map((b) => {
              const s = new Date(b.start_at), e = new Date(b.end_at);
              const top = (s.getHours() + s.getMinutes() / 60 - first) * HOUR_PX;
              const h = Math.max(30, ((e.getTime() - s.getTime()) / 3600000) * HOUR_PX - 4);
              const area = areaOf(b.area);
              const t = b.task_id ? tasks[b.task_id] : undefined;
              const steps = t?.checklist ?? [];
              return (
                <button key={b.id} onClick={() => (b.task_id ? openTaskPage(b.task_id) : b.goal_slug ? openGoalPage(b.goal_slug) : undefined)}
                  title={`${hm(b.start_at)}–${hm(b.end_at)} ${b.title}`}
                  className={cn("absolute left-1.5 right-1.5 flex flex-col overflow-hidden rounded-2xl bg-gradient-to-br px-2.5 pt-2 text-left text-white shadow-sm transition hover:-translate-y-0.5 hover:shadow-md",
                    GRAD[area], b.status === "done" && "opacity-55")}
                  style={{ top, height: h }}>
                  <span className="text-[10px] font-medium text-white/85">{hm(b.start_at)} · {b.kind === "goal" ? "goal" : AREA_LABEL[area]}</span>
                  <span className="line-clamp-2 text-sm font-medium leading-snug">{b.title}</span>
                  {steps.length > 0 && h > 70 && (
                    <span className="mt-auto -mx-2.5 h-1.5 bg-white/30"><span className="block h-full bg-white/80" style={{ width: `${(steps.filter((x) => x.done).length / steps.length) * 100}%` }} /></span>
                  )}
                </button>
              );
            })}
          </div>
        ))}
      </div>
      {todayIdx >= 0 && nowTop >= 0 && nowTop <= (last - first) * HOUR_PX && (
        <div className="pointer-events-none relative min-w-[760px]" style={{ marginTop: -(last - first) * HOUR_PX }}>
          <div className="absolute left-[56px] right-0 flex items-center" style={{ top: nowTop }}>
            <span className="h-3 w-3 rounded-full bg-accent" /><span className="h-0.5 flex-1 bg-accent/70" />
          </div>
        </div>
      )}
    </div>
  );
}
