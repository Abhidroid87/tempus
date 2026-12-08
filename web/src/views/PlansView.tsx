import { GoalCard, type GoalTile } from "./TasksView";
import { Search } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import type { Strategy, Task } from "../api";
import { api } from "../api";
import { TaskRow } from "../components/TaskRow";
import { Card, Input } from "../components/ui";

// Every task and plan in one place: what's running, scheduled, waiting (bumped / not yet placed),
// recently done, plus negotiations that still need you and decisions already locked.
export function PlansView({ tasks, version, onChanged, onEdit, onChat }: {
  tasks: Record<number, Task>; version: number; onChanged: () => void; onEdit: (id: number) => void; onChat: () => void;
}) {
  const [done, setDone] = useState<Task[]>([]);
  const [pending, setPending] = useState<Strategy[]>([]);
  const [locked, setLocked] = useState<Strategy[]>([]);
  const [q, setQ] = useState("");
  useEffect(() => {
    Promise.all([api<Task[]>("/tasks?status=done"), api<Strategy[]>("/strategies"), api<Strategy[]>("/strategies?status=locked")])
      .then(([d, p, l]) => { setDone(d.slice(0, 30)); setPending(p); setLocked(l); });
  }, [version]);
  const match = (t: Task) => t.title.toLowerCase().includes(q.toLowerCase());
  const all = useMemo(() => Object.values(tasks).filter(match), [tasks, q]); // eslint-disable-line react-hooks/exhaustive-deps
  const groups: [string, Task[]][] = [
    ["In progress", all.filter((t) => ["in_progress", "paused"].includes(t.status))],
    ["Scheduled", all.filter((t) => t.status === "scheduled").sort((a, b) => a.tier - b.tier)],
    ["Waiting for a slot", all.filter((t) => t.status === "pending")],
    ["Done recently", done.filter(match)],
  ];
  const [goals, setGoals] = useState<GoalTile[]>([]);
  useEffect(() => { api<{ goals: GoalTile[] }>("/tasks/board").then((b) => setGoals(b.goals)).catch(() => undefined); }, [version]);
  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-2xl">All plans & backlog</h2>
          <p className="text-sm text-muted">{all.length} open tasks · {pending.length} plans waiting for you · {locked.length} locked decisions</p>
        </div>
        <label className="relative w-72"><Search size={14} className="absolute left-2.5 top-2.5 text-muted" />
          <Input className="pl-8" placeholder="Filter tasks" value={q} onChange={(e) => setQ(e.target.value)} />
        </label>
      </header>
      {goals.length > 0 && (
        <section className="space-y-2">
          <h3 className="text-sm font-semibold uppercase tracking-wide text-muted">Long-term goals</h3>
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">{goals.map((g) => <GoalCard key={g.slug} g={g} />)}</div>
        </section>
      )}
      <div className="grid gap-4 xl:grid-cols-3">
        <div className="space-y-4 xl:col-span-2">
          {groups.map(([title, list]) => list.length > 0 && (
            <section key={title} className="space-y-1.5">
              <h3 className="text-sm">{title} <span className="text-muted">· {list.length}</span></h3>
              {list.map((t) => <TaskRow key={t.id} task={t} onChanged={onChanged} onOpen={onEdit} />)}
            </section>
          ))}
        </div>
        <div className="space-y-4">
          <Card>
            <h3 className="mb-2 text-sm">Plans waiting for you</h3>
            {pending.length === 0 && <p className="text-sm text-muted">None. Drop a plan into the chat or your vault's Inbox.</p>}
            <ul className="space-y-1.5 text-sm">{pending.map((p) => (
              <li key={p.id} className="flex items-center justify-between gap-2"><span className="truncate">{p.title}</span>
                <button className="shrink-0 text-xs text-accent underline" onClick={onChat}>{p.status.replace(/_/g, " ")} →</button></li>
            ))}</ul>
          </Card>
          <Card>
            <h3 className="mb-2 text-sm">Locked decisions</h3>
            <ul className="space-y-1 text-sm">{locked.map((p) => <li key={p.id} className="truncate">{p.title} <span className="text-muted">· option {p.chosen_option}</span></li>)}</ul>
            {locked.length === 0 && <p className="text-sm text-muted">No decisions yet.</p>}
          </Card>
        </div>
      </div>
    </div>
  );
}
