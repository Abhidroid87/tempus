import { YourDay } from "../components/YourDay";
import { NudgeCard } from "../components/NudgeCard";
import { CalendarPlus, Coffee } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import type { ActivityDay, Block, DailyAnalytics, Dashboard, Ghost, Task } from "../api";
import { api, mins } from "../api";
import { AppBars } from "../components/AppBars";
import { DayRibbon } from "../components/DayRibbon";
import { FocusCard } from "../components/FocusCard";
import { PeriodNav } from "../components/PeriodNav";
import { GoalSlot } from "../components/SlotsGrid";
import { TaskRow } from "../components/TaskRow";
import { Button, Card, ErrorText, cn } from "../components/ui";
import { addDays, go, isoDay } from "../lib/router";

// Today, laid out like ActivityWatch's Activity page: heading + muted metadata, period controls,
// a daily-usage strip you can click, then Planned vs Actual, the ongoing task, top apps,
// and the day's tasks as super-productivity-style rows.
interface Props {
  day: string; dash: Dashboard; tasks: Record<number, Task>; anchorGoal: Record<number, string>;
  ghost: Ghost[] | null; version: number;
  onChanged: () => void; onEdit: (id: number) => void; onFocus: () => void; clearGhost: () => void; onFill: () => void;
  onReview: () => void; onChat?: (prefill: string) => void;
}

export function TodayView({ day, dash, tasks, anchorGoal, ghost, version, onChanged, onEdit, onFocus, clearGhost, onFill, onReview, onChat }: Props) {
  const [blocks, setBlocks] = useState<Block[]>([]);
  const [activity, setActivity] = useState<ActivityDay | null>(null);
  const [usage, setUsage] = useState<DailyAnalytics | null>(null);
  const [error, setError] = useState<string | null>(null);
  const isToday = day === isoDay(new Date());

  useEffect(() => {
    const start = new Date(`${day}T00:00:00`), end = new Date(`${addDays(day, 1)}T00:00:00`);
    const q = new URLSearchParams({ start: start.toISOString(), end: end.toISOString(), include_routine: "true" });
    Promise.all([api<Block[]>(`/schedule?${q}`), api<ActivityDay>(`/activity/day?day=${day}`), api<DailyAnalytics>("/analytics/daily?days=7")])
      .then(([b, a, u]) => { setBlocks(b); setActivity(a); setUsage(u); setError(null); })
      .catch((e) => setError(e.message));
  }, [day, version]);

  const tiers = useMemo(() => Object.fromEntries(Object.values(tasks).map((t) => [t.id, t.tier])), [tasks]);
  const taskBlocks = blocks.filter((b) => b.kind === "task" && b.status !== "superseded");
  const goalSlots = blocks.filter((b) => b.kind === "goal");
  const routine = blocks.filter((b) => b.kind === "routine");
  const planned = taskBlocks.filter((b) => b.status !== "preempted").reduce((m, b) => m + (new Date(b.end_at).getTime() - new Date(b.start_at).getTime()) / 60000, 0);
  const pcMin = activity?.events.reduce((m, e) => m + (new Date(e.end_at).getTime() - new Date(e.start_at).getTime()) / 60000, 0) ?? 0;
  const apps = useMemo(() => {
    const by: Record<string, number> = {};
    activity?.events.forEach((e) => { by[e.app] = (by[e.app] ?? 0) + (new Date(e.end_at).getTime() - new Date(e.start_at).getTime()) / 60000; });
    return Object.entries(by).map(([name, minutes]) => ({ name, minutes })).sort((a, b) => b.minutes - a.minutes);
  }, [activity]);
  const top = Math.max(1, ...(usage?.days.map((d) => Math.max(d.planned_min, d.pc_active_min)) ?? [1]));

  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-2xl">
            {isToday ? "Dashboard" : "Day"} <span className="text-muted">{new Date(`${day}T12:00:00`).toLocaleDateString([], { weekday: "long", day: "numeric", month: "long" })}</span>
          </h2>
          <p className="text-sm text-muted">
            <b>Planned</b> {mins(Math.round(planned))} · <b>Done</b> {isToday ? mins(dash.today.done_min) : "—"} · <b>PC active</b>{" "}
            {activity?.available ? mins(Math.round(pcMin)) : "ActivityWatch off"} · <b>Model</b> {dash.model}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {isToday && <Button onClick={onFill}><CalendarPlus size={14} /> Fill my free time</Button>}
          <PeriodNav day={day} onDay={(d) => go("today", d)} />
        </div>
      </header>
      {isToday && <YourDay blocks={blocks} version={version} onReview={onReview} onChanged={onChanged} />}
      {isToday && <NudgeCard version={version} onChanged={onChanged} onChat={onChat} />}

      {usage && (
        <div className="flex h-16 items-end gap-1.5" aria-label="Last 7 days">
          {usage.days.map((d) => (
            <button key={d.date} onClick={() => go("today", d.date)} title={`${d.date}: planned ${mins(d.planned_min)}, done ${mins(d.done_min)}, PC ${mins(d.pc_active_min)}`}
              className={cn("group flex h-full flex-1 flex-col justify-end rounded-aw px-1 hover:bg-hover", d.date === day && "bg-hover")}>
              <div className="flex items-end gap-0.5">
                <div className="flex-1 rounded-t-sm bg-accent/30" style={{ height: `${(d.planned_min / top) * 44}px` }} />
                <div className="flex-1 rounded-t-sm bg-accent" style={{ height: `${(d.done_min / top) * 44}px` }} />
                <div className="flex-1 rounded-t-sm bg-active" style={{ height: `${(d.pc_active_min / top) * 44}px` }} />
              </div>
              <span className={cn("mt-0.5 text-center text-[10px] text-muted", d.date === day && "font-semibold text-ink")}>
                {new Date(`${d.date}T12:00:00`).toLocaleDateString([], { weekday: "short" })}
              </span>
            </button>
          ))}
        </div>
      )}
      <ErrorText error={error} />

      <Card className="p-2">
        <DayRibbon day={day} blocks={blocks} tiers={tiers} activity={activity} ghost={ghost} onSelectTask={onEdit} />
        {ghost && (
          <div className="flex justify-between px-2 pt-1 text-xs text-muted">
            <span>Dashed lane = the plan if you lock the draft in.</span>
            <button className="underline" onClick={clearGhost}>Hide preview</button>
          </div>
        )}
      </Card>

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="lg:col-span-2">
          {isToday ? <FocusCard dash={dash} onChanged={onChanged} onEdit={onEdit} onFocus={onFocus} />
            : <Card><p className="text-sm text-muted">Viewing {day}. The ongoing task lives on today's page.</p></Card>}
        </div>
        <Card>
          <h3 className="mb-2 text-sm">Top applications</h3>
          <AppBars items={apps.map((a) => ({ name: a.name, minutes: a.minutes }))} max={6}
            empty={activity?.available ? "No activity recorded for this day" : "Start ActivityWatch to see real PC activity"} />
        </Card>
      </div>

      <section className="space-y-2">
        <h3 className="text-sm">Tasks for the day</h3>
        {taskBlocks.length === 0 && <p className="text-sm text-muted">No task blocks on this day.</p>}
        {taskBlocks.map((b) => tasks[b.task_id!] ? (
          <TaskRow key={b.id} task={tasks[b.task_id!]} block={b} onChanged={onChanged} onOpen={onEdit} />
        ) : (
          <div key={b.id} className="rounded-aw border border-line bg-paper px-3 py-2 text-sm text-muted">{b.title} · {b.status}</div>
        ))}
      </section>

      {goalSlots.length > 0 && (
        <section className="space-y-2">
          <h3 className="text-sm">Long-term goal slots</h3>
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {goalSlots.map((b) => <GoalSlot key={b.id} block={b} slug={anchorGoal[b.anchor_id ?? -1]} onChanged={onChanged} />)}
          </div>
        </section>
      )}
      {routine.length > 0 && (
        <p className="flex flex-wrap items-center gap-1.5 text-xs text-muted">
          <Coffee size={14} /> Silent anchors:
          {routine.map((b) => <span key={b.id} className="rounded-aw bg-routine/60 px-1.5 py-0.5">{b.title}</span>)}
        </p>
      )}
    </div>
  );
}
