import { BookOpen, ChevronDown, ChevronRight, Coffee, Play } from "lucide-react";
import { useEffect, useState } from "react";
import type { Block, Journal, PracticeItem, Task } from "../api";
import { api, hm, mins, today } from "../api";
import { areaColor } from "../lib/areas";
import { openGoalPage, openTaskPage } from "../lib/router";
import { Badge, Button, Card, Textarea, TierBadge, cn } from "./ui";

// Bento grid of today's slots. Task tiles expand into detail + actions; goal slots carry the
// progress journal inline (it writes into your Obsidian journal note); routine anchors stay quiet.
interface Props {
  blocks: Block[]; tasks: Record<number, Task>; anchorGoal: Record<number, string>;
  onEdit?: (id: number) => void; onChanged: () => void; // tiles open the task page themselves
}

export function SlotsGrid({ blocks, tasks, anchorGoal, onChanged }: Props) {
  const routine = blocks.filter((b) => b.kind === "routine");
  const slots = blocks.filter((b) => b.kind !== "routine" && b.status !== "superseded");
  return (
    <div className="space-y-3">
      {routine.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 text-xs text-muted">
          <Coffee size={14} /> Silent anchors:
          {routine.map((b) => <span key={b.id} className="rounded bg-routine/40 px-1.5 py-0.5">{b.title} {hm(b.start_at)}</span>)}
        </div>
      )}
      {slots.length === 0 && <p className="text-sm text-muted">No slots today yet.</p>}
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {slots.map((b) => b.kind === "goal"
          ? <GoalSlot key={b.id} block={b} slug={anchorGoal[b.anchor_id ?? -1]} onChanged={onChanged} />
          : <TaskTile key={b.id} block={b} task={tasks[b.task_id ?? -1]} onChanged={onChanged} />)}
      </div>
    </div>
  );
}

function TaskTile({ block, task, onChanged }: { block: Block; task?: Task; onChanged: () => void }) {
  const [open, setOpen] = useState(false);
  const done = ["done", "missed", "preempted", "paused"].includes(block.status);
  return (
    <Card className={cn("p-3 transition hover:-translate-y-0.5", done && "opacity-60", block.status === "active" && "ring-2 ring-ink")}
      style={{ background: `color-mix(in srgb, ${areaColor(task?.area ?? block.area)} 7%, var(--color-paper))`,
               boxShadow: `inset 3px 0 0 ${areaColor(task?.area ?? block.area)}` }}>
      <button className="flex w-full items-start gap-2 text-left" onClick={() => setOpen(!open)}>
        {open ? <ChevronDown size={16} className="mt-0.5" /> : <ChevronRight size={16} className="mt-0.5" />}
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-medium">{block.title}</p>
          <p className="text-xs text-muted">{hm(block.start_at)}–{hm(block.end_at)} · {block.status}</p>
        </div>
        {task && <TierBadge tier={task.tier} />}
      </button>
      {open && task && (
        <div className="mt-2 space-y-2 border-t border-line pt-2 text-sm">
          {task.why && <p className="text-muted">{task.why}</p>}
          <p className="text-xs text-muted">
            {mins(task.remaining_min)} left of {mins(task.estimate_min)} · {task.cognitive_demand.replace("_", " ")}
            {task.time_windows_text !== "any" && ` · only ${task.time_windows_text}`}
            {task.deadline && ` · due ${new Date(task.deadline).toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" })}`}
          </p>
          {task.checklist.length > 0 && <p className="text-xs">{task.checklist.filter((c) => c.done).length}/{task.checklist.length} subtasks done</p>}
          <div className="flex gap-2">
            {block.status === "planned" && (
              <Button onClick={() => api(`/blocks/${block.id}/start`, { method: "POST" }).then(onChanged)}><Play size={13} /> Start</Button>
            )}
            <Button variant="soft" onClick={() => openTaskPage(task.id)}>Open task</Button>
          </div>
        </div>
      )}
    </Card>
  );
}

export function GoalSlot({ block, slug, onChanged }: { block: Block; slug?: string; onChanged: () => void }) {
  const [open, setOpen] = useState(false);
  const [j, setJ] = useState<Journal | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  useEffect(() => {
    if (open && slug && !j) api<Journal>(`/goals/${slug}/journal/${today()}`).then(setJ);
  }, [open, slug, j]);
  const [practice, setPractice] = useState<PracticeItem[] | null>(null);
  const loadPractice = () => slug && api<PracticeItem[]>(`/goals/${slug}/practice`).then(setPractice).catch(() => setPractice([]));
  useEffect(() => { void loadPractice(); }, [slug]); // eslint-disable-line react-hooks/exhaustive-deps
  const save = () => j && slug && api<Journal>(`/goals/${slug}/journal/${today()}`, { method: "PUT", json: { did_today: j.did_today, next_ideas: j.next_ideas } })
    .then((r) => { setJ(r); setSaved("Saved to your Obsidian journal"); onChanged(); });
  return (
    <Card className={cn("border-goal/50 p-3", block.status === "active" && "ring-2 ring-goal")}>
      <button className="flex w-full items-start gap-2 text-left" onClick={() => (slug ? openGoalPage(slug) : setOpen(!open))}>
        <BookOpen size={16} className="mt-0.5 text-goal" />
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-medium">{block.title}</p>
          <p className="text-xs text-muted">{hm(block.start_at)}–{hm(block.end_at)} · goal slot · {block.status}</p>
        </div>
        <span role="button" tabIndex={0} title="Quick journal" onClick={(e) => { e.stopPropagation(); setOpen(!open); }}
          onKeyDown={(e) => { if (e.key === "Enter") { e.stopPropagation(); setOpen(!open); } }}>
          <Badge className="bg-goal/15 text-goal">{practice?.length ? `${practice.length} lesson${practice.length > 1 ? "s" : ""}` : "journal"}</Badge>
        </span>
      </button>
      {!!practice?.length && (
        <ul className="mt-2 space-y-1.5">
          {practice.map((p) => <PracticeRow key={p.id} item={p} onChanged={() => { void loadPractice(); onChanged(); }} />)}
        </ul>
      )}
      {open && (
        <div className="mt-2 space-y-2 border-t border-line pt-2">
          {!slug && <p className="text-xs text-muted">This anchor isn't linked to a goal.</p>}
          {j && (
            <>
              <Textarea placeholder="What I did today" value={j.did_today} onChange={(e) => { setJ({ ...j, did_today: e.target.value }); setSaved(null); }} />
              <Textarea placeholder="Thinking of adding next" value={j.next_ideas} onChange={(e) => { setJ({ ...j, next_ideas: e.target.value }); setSaved(null); }} />
              <div className="flex items-center gap-2">
                <Button onClick={save}>Save journal</Button>
                {saved && <span className="text-xs text-muted">{saved}</span>}
              </div>
            </>
          )}
        </div>
      )}
    </Card>
  );
}

// A lesson inside a goal (e.g. one chapter of a course): tell it how it went after each slot; "Learned it" closes it.
export function PracticeRow({ item, onChanged }: { item: PracticeItem; onChanged: () => void }) {
  const [note, setNote] = useState("");
  const [open, setOpen] = useState(false);
  const send = (done: boolean) => api(`/practice/${item.id}/note`, { json: { note, done } }).then(() => { setNote(""); setOpen(false); onChanged(); });
  const last = item.notes?.trim().split("\n").pop();
  return (
    <li className="rounded-aw border border-line px-2 py-1.5 text-sm">
      <button className="flex w-full items-center gap-2 text-left" onClick={() => setOpen(!open)}>
        <span className="h-3.5 w-3.5 shrink-0 rounded-full border-2 border-goal" />
        <span className="flex-1 truncate">{item.title}</span>
        {item.deadline && <span className="text-xs text-muted">by {new Date(item.deadline).toLocaleDateString([], { day: "numeric", month: "short" })}</span>}
      </button>
      {last && !open && <p className="ml-5 truncate text-xs text-muted">{last}</p>}
      {open && (
        <div className="ml-5 mt-1.5 space-y-1.5">
          <Textarea placeholder="How did it go? e.g. bars 1-8 fine, left hand still shaky" value={note} onChange={(e) => setNote(e.target.value)} />
          <div className="flex gap-2">
            <Button disabled={!note.trim()} onClick={() => send(false)}>Save note</Button>
            <Button variant="primary" onClick={() => send(true)}>Learned it ✓</Button>
          </div>
        </div>
      )}
    </li>
  );
}
