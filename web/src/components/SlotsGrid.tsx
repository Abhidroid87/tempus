import { BookOpen, ChevronDown, ChevronRight, Coffee, Play } from "lucide-react";
import { useEffect, useState } from "react";
import type { Block, Journal, Task } from "../api";
import { api, hm, mins, today } from "../api";
import { Badge, Button, Card, Textarea, TierBadge, cn } from "./ui";

// Bento grid of today's slots. Task tiles expand into detail + actions; goal slots carry the
// progress journal inline (it writes into your Obsidian journal note); routine anchors stay quiet.
interface Props {
  blocks: Block[]; tasks: Record<number, Task>; anchorGoal: Record<number, string>;
  onEdit: (id: number) => void; onChanged: () => void;
}

export function SlotsGrid({ blocks, tasks, anchorGoal, onEdit, onChanged }: Props) {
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
          : <TaskTile key={b.id} block={b} task={tasks[b.task_id ?? -1]} onEdit={onEdit} onChanged={onChanged} />)}
      </div>
    </div>
  );
}

function TaskTile({ block, task, onEdit, onChanged }: { block: Block; task?: Task; onEdit: (id: number) => void; onChanged: () => void }) {
  const [open, setOpen] = useState(false);
  const done = ["done", "missed", "preempted", "paused"].includes(block.status);
  return (
    <Card className={cn("p-3", done && "opacity-60", block.status === "active" && "ring-2 ring-ink")}>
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
            <Button variant="ghost" onClick={() => onEdit(task.id)}>Edit</Button>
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
  const save = () => j && slug && api<Journal>(`/goals/${slug}/journal/${today()}`, { method: "PUT", json: { did_today: j.did_today, next_ideas: j.next_ideas } })
    .then((r) => { setJ(r); setSaved("Saved to your Obsidian journal"); onChanged(); });
  return (
    <Card className={cn("border-goal/50 p-3", block.status === "active" && "ring-2 ring-goal")}>
      <button className="flex w-full items-start gap-2 text-left" onClick={() => setOpen(!open)}>
        <BookOpen size={16} className="mt-0.5 text-goal" />
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-medium">{block.title}</p>
          <p className="text-xs text-muted">{hm(block.start_at)}–{hm(block.end_at)} · goal slot · {block.status}</p>
        </div>
        <Badge className="bg-goal/15 text-goal">journal</Badge>
      </button>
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
