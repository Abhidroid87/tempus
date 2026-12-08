import { useEffect, useMemo, useState } from "react";
import type { Block, Task, Verification } from "../api";
import { api, mins } from "../api";
import { DayRibbon } from "../components/DayRibbon";
import { PeriodNav } from "../components/PeriodNav";
import { VerificationPanel } from "../components/TaskForm";
import { TaskRow } from "../components/TaskRow";
import { Button, Card, Dialog, ErrorText, cn } from "../components/ui";
import { addDays, go, isoDay } from "../lib/router";

// Week view: a multi-day timeblock strip (vis-timeline) over a Kanban of days + backlog.
// Dragging a task onto a day asks the PC model first (verify -> impact -> lock), like every edit.
export function CalendarView({ day, tasks, version, onChanged, onEdit }: {
  day: string; tasks: Record<number, Task>; version: number; onChanged: () => void; onEdit: (id: number) => void;
}) {
  const [blocks, setBlocks] = useState<Block[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [move, setMove] = useState<{ task: Task; day: string } | null>(null);
  const [over, setOver] = useState<string | null>(null);
  const days = useMemo(() => Array.from({ length: 7 }, (_, i) => addDays(day, i)), [day]);

  useEffect(() => {
    const q = new URLSearchParams({ start: new Date(`${days[0]}T00:00:00`).toISOString(), end: new Date(`${addDays(days[6], 1)}T00:00:00`).toISOString(), include_routine: "true" });
    api<Block[]>(`/schedule?${q}`).then((b) => { setBlocks(b); setError(null); }).catch((e) => setError(e.message));
  }, [days, version]);

  const tiers = useMemo(() => Object.fromEntries(Object.values(tasks).map((t) => [t.id, t.tier])), [tasks]);
  const byDay = useMemo(() => {
    const m: Record<string, { task: Task; block: Block; minutes: number }[]> = Object.fromEntries(days.map((d) => [d, []]));
    for (const b of blocks) {
      const t = b.task_id ? tasks[b.task_id] : undefined;
      const d = isoDay(new Date(b.start_at));
      if (!t || !m[d] || b.status === "superseded") continue;
      const min = (new Date(b.end_at).getTime() - new Date(b.start_at).getTime()) / 60000;
      const existing = m[d].find((x) => x.task.id === t.id);
      if (existing) existing.minutes += min; else m[d].push({ task: t, block: b, minutes: min });
    }
    return m;
  }, [blocks, tasks, days]);
  const scheduled = new Set(blocks.map((b) => b.task_id));
  const backlog = Object.values(tasks).filter((t) => !scheduled.has(t.id) && !["done", "dropped"].includes(t.status));

  const drop = (target: string) => (e: React.DragEvent) => {
    e.preventDefault(); setOver(null);
    const t = tasks[Number(e.dataTransfer.getData("text/tempus-task"))];
    if (t) setMove({ task: t, day: target });
  };

  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-2xl">Calendar <span className="text-muted">{new Date(`${days[0]}T12:00`).toLocaleDateString([], { day: "numeric", month: "short" })} – {new Date(`${days[6]}T12:00`).toLocaleDateString([], { day: "numeric", month: "short" })}</span></h2>
          <p className="text-sm text-muted">Drag a task onto a day to move it; the solver checks the domino impact before anything changes.</p>
        </div>
        <PeriodNav day={day} onDay={(d) => go("calendar", d)} step={7} />
      </header>
      <ErrorText error={error} />
      <Card className="p-2"><DayRibbon day={days[0]} days={7} blocks={blocks.filter((b) => b.kind !== "routine")} tiers={tiers} activity={null} ghost={null} onSelectTask={onEdit} /></Card>

      <div className="grid gap-3 overflow-x-auto pb-2 [grid-template-columns:repeat(8,minmax(190px,1fr))]">
        {days.map((d) => {
          const items = byDay[d] ?? [];
          const total = items.reduce((m, x) => m + x.minutes, 0);
          return (
            <section key={d} onDragOver={(e) => { e.preventDefault(); setOver(d); }} onDragLeave={() => setOver(null)} onDrop={drop(d)}
              className={cn("min-h-64 rounded-aw border bg-paper/60 p-2", over === d ? "border-accent bg-accent/5" : "border-line", d === isoDay(new Date()) && "ring-1 ring-accent/40")}>
              <button onClick={() => go("today", d)} className="mb-2 flex w-full items-baseline justify-between text-left">
                <span className="font-display text-sm">{new Date(`${d}T12:00`).toLocaleDateString([], { weekday: "short", day: "numeric" })}</span>
                <span className="text-[11px] text-muted">{mins(Math.round(total))}</span>
              </button>
              <div className="space-y-1.5">
                {items.map((x) => <TaskRow key={x.task.id} task={x.task} block={x.block} onChanged={onChanged} onOpen={onEdit} draggable compact />)}
              </div>
            </section>
          );
        })}
        <section className="min-h-64 rounded-aw border border-dashed border-line p-2">
          <p className="mb-2 font-display text-sm">Backlog <span className="text-[11px] text-muted">· not in this week</span></p>
          <div className="space-y-1.5">
            {backlog.map((t) => <TaskRow key={t.id} task={t} onChanged={onChanged} onOpen={onEdit} draggable compact />)}
            {backlog.length === 0 && <p className="text-xs text-muted">Everything fits this week.</p>}
          </div>
        </section>
      </div>
      {move && <MoveDialog move={move} onClose={() => setMove(null)} onLocked={onChanged} />}
    </div>
  );
}

function MoveDialog({ move, onClose, onLocked }: { move: { task: Task; day: string }; onClose: () => void; onLocked: () => void }) {
  const [v, setV] = useState<Verification | null>(null);
  const [error, setError] = useState<string | null>(null);
  const patch = { not_before: new Date(`${move.day}T00:00:00`).toISOString() };
  useEffect(() => {
    api<Verification>("/verify/task", { json: { task_id: move.task.id, patch, ai: false } }).then(setV).catch((e) => setError(e.message));
  }, [move]); // eslint-disable-line react-hooks/exhaustive-deps
  const lands = v?.starts_at ? isoDay(new Date(v.starts_at)) : null;
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={`Move “${move.task.title}” to ${new Date(`${move.day}T12:00`).toLocaleDateString([], { weekday: "long", day: "numeric" })}`} wide>
      {!v && !error && <p className="text-sm text-muted">Asking the solver…</p>}
      {v && lands && lands !== move.day && (
        <p className="mb-2 rounded-aw bg-goal/10 px-3 py-2 text-sm">That day is full (or outside its time windows), so the earliest fit is {new Date(v.starts_at!).toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" })}.</p>
      )}
      {v && <VerificationPanel v={v} />}
      <ErrorText error={error} />
      <div className="mt-4 flex justify-end gap-2">
        <Button onClick={onClose}>Cancel</Button>
        <Button variant="primary" disabled={!v?.lockable} onClick={() => api(`/tasks/${move.task.id}`, { method: "PATCH", json: patch }).then(() => { onLocked(); onClose(); }).catch((e) => setError(e.message))}>Lock in</Button>
      </div>
    </Dialog>
  );
}
