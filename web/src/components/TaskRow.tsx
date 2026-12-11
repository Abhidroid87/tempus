import { areaColor } from "../lib/areas";
import { CalendarClock, CheckCircle2, ChevronDown, ChevronRight, Circle, Play } from "lucide-react";
import { useState } from "react";
import type { Block, Task } from "../api";
import { api, hm, mins } from "../api";
import { TierBadge, cn } from "./ui";

// A daily task row in the style of super-productivity's task component (MIT): play button,
// title, tier pill, "spent / estimate" badge, thin progress bar, expandable subtasks.
export function TaskRow({ task, block, onChanged, onOpen, draggable, compact }: {
  task: Task; block?: Block; onChanged: () => void; onOpen: (id: number) => void; draggable?: boolean; compact?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const spent = Math.max(0, task.estimate_min - task.remaining_min);
  const pct = task.estimate_min ? Math.min(100, (spent / task.estimate_min) * 100) : 0;
  const done = task.status === "done";
  const active = block?.status === "active";
  const subs = task.checklist ?? [];
  const toggle = (id: string) => api(`/tasks/${task.id}`, { method: "PATCH", json: { checklist: subs.map((c) => (c.id === id ? { ...c, done: !c.done } : c)) } }).then(onChanged);

  return (
    <div draggable={draggable} onDragStart={(e) => e.dataTransfer.setData("text/tempus-task", String(task.id))}
      className={cn("group rounded-aw border border-line bg-paper transition hover:border-accent/50", active && "border-accent ring-1 ring-accent", done && "opacity-60", draggable && "cursor-grab")}>
      <div className={cn("flex items-center gap-2", compact ? "px-2 py-1.5" : "px-3 py-2")}>
        {block?.status === "planned" && !done ? (
          <button aria-label="Start" title="Start this block" onClick={() => api(`/blocks/${block.id}/start`, { method: "POST" }).then(onChanged)}
            className="grid h-7 w-7 shrink-0 place-items-center rounded-full border border-line text-muted hover:border-accent hover:text-accent">
            <Play size={13} />
          </button>
        ) : (
          <span className={cn("grid h-7 w-7 shrink-0 place-items-center rounded-full", active ? "bg-accent text-on-accent" : "text-muted")}>
            {done ? <CheckCircle2 size={16} /> : active ? <Play size={13} /> : <Circle size={14} />}
          </span>
        )}
        <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: areaColor(task.area) }} title={task.area} />
        <button className="min-w-0 flex-1 text-left" onClick={() => onOpen(task.id)}>
          <p className={cn("truncate text-sm", done && "line-through")}>{task.title}</p>
          {!compact && (
            <p className="flex items-center gap-1.5 text-[11px] text-muted">
              {block && <span>{hm(block.start_at)}–{hm(block.end_at)}</span>}
              {task.time_windows_text !== "any" && <span className="inline-flex items-center gap-0.5"><CalendarClock size={11} />{task.time_windows_text}</span>}
              {task.deadline && <span>· due {new Date(task.deadline).toLocaleDateString([], { weekday: "short", day: "numeric" })}</span>}
            </p>
          )}
        </button>
        <TierBadge tier={task.tier} />
        <span className="shrink-0 rounded-aw bg-hover px-1.5 py-0.5 text-[11px] tabular-nums text-muted" title="time spent / estimate">
          {mins(spent)}/{mins(task.estimate_min)}
        </span>
        {subs.length > 0 && (
          <button aria-label="Subtasks" onClick={() => setOpen(!open)} className="text-muted hover:text-ink">
            {open ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
          </button>
        )}
      </div>
      <div className="h-[3px] overflow-hidden rounded-b-aw bg-hover"><div className="h-full bg-accent" style={{ width: `${pct}%` }} /></div>
      {open && (
        <ul className="space-y-1 border-t border-line px-12 py-2">
          {subs.map((c) => (
            <li key={c.id}>
              <button className="flex items-center gap-2 text-sm" onClick={() => toggle(c.id)}>
                {c.done ? <CheckCircle2 size={14} className="text-accent" /> : <Circle size={14} className="text-muted" />}
                <span className={c.done ? "text-muted line-through" : ""}>{c.title}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
