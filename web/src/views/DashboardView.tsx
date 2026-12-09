import { ArrowUpRight, Check, Flame, Lightbulb, MessageCircle, Play, Search, Sparkles, Star, Timer, TrendingUp, Zap } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import type { Block, Dashboard, Task } from "../api";
import { api, hm, mins } from "../api";
import { DayRibbon } from "../components/DayRibbon";
import { NudgeCard } from "../components/NudgeCard";
import { YourDay } from "../components/YourDay";
import { cn } from "../components/ui";
import { AREA_LABEL, areaColor, areaOf } from "../lib/areas";
import { isoDay, openGoalPage, openTaskPage } from "../lib/router";

interface Insights {
  stats: { focus_today_min: number; focus_yesterday_min: number; blocks_done: number; blocks_planned: number; streak_days: number;
    earned_today_min: number; week_focus_min: number; last_week_focus_min: number };
  headline: string; points: { kind: string; text: string }[];
  ratings: { day: string; rating: number; helpful: string | null }[];
  last_review: { day: string; rating: number; reply?: string | null; changes: string[] } | null;
}
interface Daily { days: { date: string; planned_min: number; done_min: number }[] }

const hrs = (m: number) => (m >= 60 ? `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, "0")}m` : `${m}m`);

// The Dashboard (owner's reference: lavender, big rounded tiles, a violet hero, activity bars, a week
// strip and a to-do list). Everything clickable leads to the task's page, where its chat lives.
export function DashboardView({ dash, tasks, version, onChanged, onReview, onChat, onPalette }: {
  dash: Dashboard; tasks: Record<number, Task>; version: number; onChanged: () => void; onReview: () => void;
  onChat: (prefill: string) => void; onPalette: () => void;
}) {
  const [ins, setIns] = useState<Insights | null>(null);
  const [daily, setDaily] = useState<Daily | null>(null);
  const [blocks, setBlocks] = useState<Block[]>([]);
  useEffect(() => {
    api<Insights>("/insights").then(setIns).catch(() => undefined);
    api<Daily>("/analytics/daily?days=7").then(setDaily).catch(() => undefined);
    api<Block[]>("/schedule?include_routine=true").then(setBlocks).catch(() => undefined);
  }, [version]);
  const tiers = useMemo(() => Object.fromEntries(Object.values(tasks).map((t) => [t.id, t.tier])), [tasks]);
  const st = ins?.stats;
  return (
    <div className="space-y-5">
      <section className="grid gap-5 xl:grid-cols-12">
        <div className="space-y-3 xl:col-span-7">
          <p className="text-sm text-muted">{greeting()} · {new Date().toLocaleDateString([], { weekday: "long", day: "numeric", month: "long" })}</p>
          <AskBar onChat={onChat} onPalette={onPalette} />
        </div>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 xl:col-span-5">
          <Stat label="Focus today" value={st ? hrs(st.focus_today_min) : "–"} delta={st ? st.focus_today_min - st.focus_yesterday_min : 0} unit="m" />
          <Stat label="Blocks done" value={st ? `${st.blocks_done}/${st.blocks_planned}` : "–"} />
          <Stat label="Streak" value={st ? `${st.streak_days} d` : "–"} icon={<Flame size={13} className="text-[#ff8a3d]" />} />
          <Stat label="Earned" value={st ? `${st.earned_today_min} min` : "–"} icon={<Star size={13} className="text-[#f6b93b]" />} />
        </div>
      </section>

      <section className="grid gap-5 lg:grid-cols-12">
        <NowCard dash={dash} tasks={tasks} onChanged={onChanged} className="lg:col-span-4 xl:col-span-3" />
        <UpNext blocks={dash.next} className="lg:col-span-4 xl:col-span-3" />
        <Activity daily={daily} ins={ins} className="lg:col-span-4 xl:col-span-6" />
      </section>

      <YourDay blocks={blocks} version={version} onReview={onReview} onChanged={onChanged} />
      <NudgeCard version={version} onChanged={onChanged} onChat={onChat} />

      <section className="grid gap-5 lg:grid-cols-12">
        <WeekSchedule version={version} className="lg:col-span-7" />
        <TodoList blocks={blocks} tasks={tasks} onChanged={onChanged} className="lg:col-span-5" />
      </section>

      <section className="grid gap-5 lg:grid-cols-12">
        <InsightsCard ins={ins} onReview={onReview} onChat={onChat} className="lg:col-span-7" />
        <GoalsCard dash={dash} className="lg:col-span-5" />
      </section>

      <section className="tile p-4">
        <p className="mb-2 px-1 text-sm font-semibold">Today's timeline</p>
        <DayRibbon day={isoDay(new Date())} blocks={blocks} tiers={tiers} activity={null} ghost={null}
          onSelectTask={(id) => openTaskPage(id)} />
      </section>
    </div>
  );
}

const greeting = () => { const h = new Date().getHours(); return h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening"; };

function AskBar({ onChat, onPalette }: { onChat: (t: string) => void; onPalette: () => void }) {
  const [q, setQ] = useState("");
  return (
    <form onSubmit={(e) => { e.preventDefault(); if (q.trim()) onChat(q.trim()); }}
      className="flex items-center gap-3 border-b-2 border-line pb-2 focus-within:border-accent">
      <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ask Tempus or plan something…"
        className="min-w-0 flex-1 bg-transparent font-display text-3xl tracking-tight outline-none placeholder:text-ink/80" />
      <button type="button" onClick={onPalette} title="Search tasks & commands (Ctrl K)"
        className="grid h-10 w-10 place-items-center rounded-full bg-paper shadow-sm hover:text-accent"><Search size={18} /></button>
    </form>
  );
}

function Stat({ label, value, delta, unit, icon }: { label: string; value: string; delta?: number; unit?: string; icon?: React.ReactNode }) {
  return (
    <div className="space-y-1">
      <p className="flex items-center gap-1 text-xs text-muted">{icon}{label}</p>
      <p className="flex items-baseline gap-1.5 font-display text-2xl tabular-nums">
        {value}
        {delta !== undefined && delta !== 0 && (
          <span className={cn("rounded-full px-1.5 py-0.5 font-sans text-[10px] font-semibold", delta > 0 ? "bg-[#dff7e8] text-[#1f8f5a]" : "bg-[#ffe3e8] text-tier1")}>
            {delta > 0 ? "+" : ""}{delta}{unit}
          </span>
        )}
      </p>
    </div>
  );
}

// The violet hero: what you're on right now, how long is left, and one click into its page.
function NowCard({ dash, tasks, onChanged, className }: { dash: Dashboard; tasks: Record<number, Task>; onChanged: () => void; className?: string }) {
  const b = dash.current;
  const task = b?.task_id ? tasks[b.task_id] : undefined;
  const now = Date.now();
  const left = b ? Math.max(0, Math.round((new Date(b.end_at).getTime() - now) / 60000)) : 0;
  const total = b ? Math.max(1, (new Date(b.end_at).getTime() - new Date(b.start_at).getTime()) / 60000) : 1;
  const steps = task?.checklist ?? [];
  const open = () => (b?.task_id ? openTaskPage(b.task_id) : b?.kind === "goal" && dash.focus && "goal" in dash.focus && dash.focus.goal ? openGoalPage(dash.focus.goal.slug) : undefined);
  return (
    <div className={cn("relative flex min-h-[230px] flex-col overflow-hidden rounded-[26px] bg-gradient-to-br from-[#8f73ff] via-accent to-[#6b4bea] p-5 text-white shadow-[0_18px_40px_-18px] shadow-accent", className)}>
      <div className="pointer-events-none absolute -right-10 -top-10 h-40 w-40 rounded-full bg-white/10" />
      <div className="pointer-events-none absolute -bottom-16 -left-6 h-44 w-44 rounded-full bg-white/10" />
      <div className="flex items-start justify-between">
        <p className="text-sm font-medium text-white/80">{b ? (b.status === "active" ? "In progress" : "Now") : "Nothing running"}</p>
        {b && (
          <div className="flex gap-1.5">
            {b.task_id && <button onClick={() => openTaskPage(b.task_id!)} title="Talk about this task" className="grid h-8 w-8 place-items-center rounded-full bg-white/20 hover:bg-white/30"><MessageCircle size={15} /></button>}
            <button onClick={open} title="Open" className="grid h-8 w-8 place-items-center rounded-full bg-white/20 hover:bg-white/30"><ArrowUpRight size={16} /></button>
          </div>
        )}
      </div>
      {b ? (
        <>
          <p className="mt-2 line-clamp-2 font-display text-xl leading-snug">{b.title}</p>
          {task?.deadline && <p className="text-xs text-white/75">due {new Date(task.deadline).toLocaleDateString([], { weekday: "short", day: "numeric", month: "short" })}</p>}
          <div className="mt-auto space-y-2 pt-4">
            <div className="flex items-end gap-2">
              <span className="font-display text-5xl tabular-nums leading-none">{left}</span>
              <span className="pb-1 text-xs text-white/80">min left · {hm(b.start_at)}–{hm(b.end_at)}{steps.length ? ` · ${steps.filter((x) => x.done).length}/${steps.length} steps` : ""}</span>
            </div>
            <div className="h-1.5 overflow-hidden rounded-full bg-white/25"><div className="h-full rounded-full bg-white" style={{ width: `${Math.min(100, (1 - left / total) * 100)}%` }} /></div>
            {b.task_id && (
              <div className="flex gap-2 pt-1">
                {b.status === "planned" && (
                  <button onClick={() => api(`/blocks/${b.id}/start`, { method: "POST" }).then(onChanged)}
                    className="flex items-center gap-1 rounded-full bg-white px-3 py-1.5 text-xs font-semibold text-accent"><Play size={12} /> Start</button>
                )}
                <button onClick={() => openTaskPage(b.task_id!)} className="rounded-full bg-white/20 px-3 py-1.5 text-xs font-medium hover:bg-white/30">Open task</button>
              </div>
            )}
          </div>
        </>
      ) : (
        <div className="mt-auto">
          <p className="font-display text-xl">{dash.next[0] ? dash.next[0].title : "Your day is clear"}</p>
          <p className="text-xs text-white/80">{dash.next[0] ? `next at ${hm(dash.next[0].start_at)}` : "Ask Tempus to plan something"}</p>
        </div>
      )}
    </div>
  );
}

function UpNext({ blocks, className }: { blocks: Block[]; className?: string }) {
  return (
    <div className={cn("tile flex flex-col gap-3 p-5", className)}>
      <p className="flex items-center justify-between font-semibold">Up next <Timer size={16} className="text-muted" /></p>
      {blocks.length === 0 && <p className="text-sm text-muted">Nothing else planned today.</p>}
      {blocks.slice(0, 4).map((b) => (
        <button key={b.id} onClick={() => (b.task_id ? openTaskPage(b.task_id) : b.goal_slug ? openGoalPage(b.goal_slug) : undefined)}
          className="group flex items-center gap-3 rounded-2xl bg-wash px-3 py-2.5 text-left transition hover:bg-accent-soft">
          <span className="h-9 w-1.5 shrink-0 rounded-full" style={{ background: areaColor(b.area) }} />
          <span className="min-w-0 flex-1">
            <span className="block truncate text-sm font-medium">{b.title}</span>
            <span className="text-xs text-muted">{hm(b.start_at)}–{hm(b.end_at)} · {b.kind === "goal" ? "goal" : AREA_LABEL[areaOf(b.area)]}</span>
          </span>
          {b.task_id && <MessageCircle size={15} className="text-muted opacity-0 transition group-hover:opacity-100" />}
        </button>
      ))}
    </div>
  );
}

// "Track your activity": planned vs. done focus per day this week, today highlighted.
function Activity({ daily, ins, className }: { daily: Daily | null; ins: Insights | null; className?: string }) {
  const days = daily?.days ?? [];
  const top = Math.max(60, ...days.map((d) => Math.max(d.planned_min, d.done_min)));
  const today = isoDay(new Date());
  const wk = ins?.stats;
  const change = wk && wk.last_week_focus_min ? Math.round(((wk.week_focus_min - wk.last_week_focus_min) / wk.last_week_focus_min) * 100) : null;
  return (
    <div className={cn("tile flex flex-col p-5", className)}>
      <div className="flex items-start justify-between">
        <div>
          <p className="font-semibold">Track your activity</p>
          <p className="text-xs text-muted">Focused minutes, planned vs. done · last 7 days</p>
        </div>
        {change !== null && (
          <span className={cn("flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium", change >= 0 ? "bg-[#dff7e8] text-[#1f8f5a]" : "bg-[#ffe3e8] text-tier1")}>
            <TrendingUp size={12} /> {change >= 0 ? "+" : ""}{change}% vs last week
          </span>
        )}
      </div>
      <div className="mt-4 flex flex-1 items-end gap-3">
        <div className="space-y-4 pr-2">
          <div><p className="font-display text-2xl tabular-nums">{wk ? hrs(wk.week_focus_min) : "–"}</p><p className="text-xs text-muted">this week</p></div>
          <div><p className="font-display text-2xl tabular-nums">{wk ? hrs(wk.last_week_focus_min) : "–"}</p><p className="text-xs text-muted">last week</p></div>
        </div>
        <div className="flex h-40 flex-1 items-end justify-between gap-2">
          {days.map((d) => {
            const isToday = d.date === today;
            return (
              <div key={d.date} className="flex h-full flex-1 flex-col items-center justify-end gap-1.5" title={`${d.date}: planned ${mins(d.planned_min)}, done ${mins(d.done_min)}`}>
                <div className="relative flex w-full max-w-[38px] flex-1 items-end">
                  <div className="absolute bottom-0 w-full rounded-[12px] bg-accent-soft" style={{ height: `${(d.planned_min / top) * 100}%` }} />
                  <div className={cn("relative w-full rounded-[12px] transition-all duration-700", isToday ? "bg-accent" : "bg-accent/70")}
                    style={{ height: `${(d.done_min / top) * 100}%`, minHeight: d.done_min ? 6 : 0 }} />
                </div>
                <span className={cn("text-[11px]", isToday ? "font-semibold text-accent" : "text-muted")}>
                  {new Date(`${d.date}T12:00:00`).toLocaleDateString([], { weekday: "short" })}
                </span>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}

// "My schedule": this week as circles (filled by how much got done); pick a day to see its blocks.
function WeekSchedule({ version, className }: { version: number; className?: string }) {
  const start = useMemo(() => { const d = new Date(); d.setHours(0, 0, 0, 0); d.setDate(d.getDate() - ((d.getDay() + 6) % 7)); return d; }, []);
  const [sel, setSel] = useState(isoDay(new Date()));
  const [week, setWeek] = useState<Block[]>([]);
  useEffect(() => {
    const end = new Date(start); end.setDate(end.getDate() + 7);
    api<Block[]>(`/schedule?start=${encodeURIComponent(start.toISOString())}&end=${encodeURIComponent(end.toISOString())}`).then(setWeek).catch(() => undefined);
  }, [start, version]);
  const days = Array.from({ length: 7 }, (_, i) => { const d = new Date(start); d.setDate(d.getDate() + i); return d; });
  const ofDay = (iso: string) => week.filter((b) => isoDay(new Date(b.start_at)) === iso && b.kind !== "routine");
  const list = ofDay(sel);
  return (
    <div className={cn("tile p-5", className)}>
      <div className="mb-4 flex items-center justify-between">
        <p className="font-semibold">My schedule</p>
        <span className="rounded-full bg-wash px-3 py-1 text-xs text-muted">{start.toLocaleDateString([], { month: "long" })}</span>
      </div>
      <div className="grid gap-5 md:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
        <div className="grid grid-cols-7 gap-2 text-center">
          {days.map((d) => {
            const iso = isoDay(d);
            const bs = ofDay(iso);
            const done = bs.filter((b) => b.status === "done").length;
            const ratio = bs.length ? done / bs.length : 0;
            return (
              <button key={iso} onClick={() => setSel(iso)} className="space-y-1.5">
                <span className="block text-[11px] text-muted">{d.toLocaleDateString([], { weekday: "short" })}</span>
                <span className={cn("mx-auto grid h-11 w-11 place-items-center rounded-full text-sm font-medium transition",
                  sel === iso ? "bg-accent text-white shadow-[0_6px_14px_-6px] shadow-accent" : bs.length ? "text-ink" : "bg-wash text-muted")}
                  style={sel !== iso && bs.length ? { background: `color-mix(in srgb, var(--color-accent) ${12 + ratio * 40}%, var(--color-paper))` } : undefined}>
                  {d.getDate()}
                </span>
                <span className="block text-[10px] text-muted">{bs.length ? `${bs.length} block${bs.length > 1 ? "s" : ""}` : ""}</span>
              </button>
            );
          })}
        </div>
        <div className="space-y-2">
          {list.length === 0 && <p className="rounded-2xl bg-wash p-4 text-sm text-muted">Nothing planned on this day.</p>}
          {list.slice(0, 5).map((b) => (
            <button key={b.id} onClick={() => (b.task_id ? openTaskPage(b.task_id) : b.goal_slug ? openGoalPage(b.goal_slug) : undefined)}
              className="flex w-full items-center gap-3 rounded-2xl border border-line/70 px-3 py-2 text-left transition hover:border-accent/40 hover:bg-accent-soft/50">
              <span className="w-12 shrink-0 text-xs tabular-nums text-muted">{hm(b.start_at)}</span>
              <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: areaColor(b.area) }} />
              <span className={cn("flex-1 truncate text-sm", b.status === "done" && "text-muted line-through")}>{b.title}</span>
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}

function TodoList({ blocks, tasks, onChanged, className }: { blocks: Block[]; tasks: Record<number, Task>; onChanged: () => void; className?: string }) {
  const ids = [...new Set(blocks.filter((b) => b.task_id).map((b) => b.task_id!))];
  const list = ids.map((id) => tasks[id]).filter(Boolean);
  const done = (t: Task) => t.status === "done";
  return (
    <div className={cn("tile p-5", className)}>
      <div className="mb-3 flex items-center justify-between">
        <p className="font-semibold">Today's to-do</p>
        <span className="text-xs text-muted">{list.filter(done).length}/{list.length} done</span>
      </div>
      {list.length === 0 && <p className="text-sm text-muted">Nothing on today's list yet.</p>}
      <ul className="space-y-1">
        {list.slice(0, 7).map((t) => (
          <li key={t.id} className="flex items-center gap-3 rounded-2xl px-2 py-2 transition hover:bg-wash">
            <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl text-xs font-bold text-white" style={{ background: areaColor(t.area) }}>
              {AREA_LABEL[areaOf(t.area)].slice(0, 2).toUpperCase()}
            </span>
            <button onClick={() => openTaskPage(t.id)} className="min-w-0 flex-1 text-left">
              <span className={cn("block truncate text-sm font-medium", done(t) && "text-muted line-through")}>{t.title}</span>
              <span className="block truncate text-xs text-muted">{t.why || `${mins(t.remaining_min)} left`}</span>
            </button>
            <button title={done(t) ? "Done" : "Mark done"} disabled={done(t)}
              onClick={() => api(`/tasks/${t.id}`, { method: "PATCH", json: { status: "done" } }).then(onChanged)}
              className={cn("grid h-6 w-6 shrink-0 place-items-center rounded-full border-2 transition",
                done(t) ? "border-[#1f8f5a] bg-[#1f8f5a] text-white" : "border-line hover:border-accent")}>
              {done(t) && <Check size={13} />}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

// Tempus's read of how things are going, plus the feedback loop (your day ratings and what changed).
function InsightsCard({ ins, onReview, onChat, className }: { ins: Insights | null; onReview: () => void; onChat: (t: string) => void; className?: string }) {
  const icon = (k: string) => ({ trend: TrendingUp, plan: Check, energy: Zap, friction: Lightbulb, balance: Sparkles, experiment: Sparkles }[k] ?? Sparkles);
  return (
    <div className={cn("tile p-5", className)}>
      <div className="mb-3 flex items-start justify-between gap-3">
        <div>
          <p className="flex items-center gap-1.5 font-semibold"><Sparkles size={15} className="text-accent" /> Insights & feedback</p>
          <p className="text-sm text-muted">{ins?.headline ?? "Learning how your days go…"}</p>
        </div>
        <button onClick={onReview} className="shrink-0 rounded-full bg-accent-soft px-3 py-1.5 text-xs font-medium text-accent hover:bg-accent hover:text-white">How's today going?</button>
      </div>
      <ul className="grid gap-2 sm:grid-cols-2">
        {(ins?.points ?? []).map((p, i) => {
          const I = icon(p.kind);
          return (
            <li key={i} className="flex gap-2.5 rounded-2xl bg-wash p-3 text-sm">
              <I size={15} className="mt-0.5 shrink-0 text-accent" /><span>{p.text}</span>
            </li>
          );
        })}
        {ins && ins.points.length === 0 && <li className="text-sm text-muted">Finish a few blocks and Tempus starts telling you what it sees.</li>}
      </ul>
      {ins?.last_review && (
        <div className="mt-3 rounded-2xl border border-line/70 p-3 text-sm">
          <p className="text-xs text-muted">Your last review ({new Date(`${ins.last_review.day}T12:00`).toLocaleDateString([], { weekday: "long" })}, {"★".repeat(ins.last_review.rating)})</p>
          {ins.last_review.reply && <p className="mt-1">{ins.last_review.reply}</p>}
          {ins.last_review.changes.length > 0 && <p className="mt-1 text-xs text-muted">Changed: {ins.last_review.changes.join(" · ")}</p>}
        </div>
      )}
      <div className="mt-3 flex items-center justify-between gap-2">
        <div className="flex items-end gap-1" title="Your day ratings, last two weeks">
          {(ins?.ratings ?? []).map((r) => (
            <span key={r.day} className="w-2.5 rounded-full bg-accent/70" style={{ height: `${6 + r.rating * 5}px` }} />
          ))}
        </div>
        <button onClick={() => onChat("Look at how my last week went and suggest what to change.")} className="text-xs text-accent hover:underline">
          Ask Tempus for a weekly review →
        </button>
      </div>
    </div>
  );
}

function GoalsCard({ dash, className }: { dash: Dashboard; className?: string }) {
  const goals = dash.goals.filter((g) => g.kind === "habit");
  return (
    <div className={cn("tile p-5", className)}>
      <p className="mb-3 font-semibold">Long-term goals</p>
      {goals.length === 0 && <p className="text-sm text-muted">No goals yet. Tell Tempus in Chat what you want to get better at.</p>}
      <div className="space-y-3">
        {goals.map((g) => (
          <button key={g.slug} onClick={() => openGoalPage(g.slug)} className="block w-full space-y-1.5 text-left">
            <span className="flex justify-between text-sm"><span className="font-medium">{g.title}</span>
              <span className="tabular-nums text-muted">{Math.round(g.odds.p_hit_target * 100)}% on track</span></span>
            <span className="block h-2 overflow-hidden rounded-full bg-wash">
              <span className="block h-full rounded-full" style={{ width: `${Math.round(g.odds.mean * 100)}%`, background: areaColor(g.area) }} />
            </span>
          </button>
        ))}
      </div>
    </div>
  );
}
