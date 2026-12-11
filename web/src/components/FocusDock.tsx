import { CheckCircle2, Circle, Maximize2, Pause, Play, Square } from "lucide-react";
import { useEffect, useState } from "react";
import type { Block, Task } from "../api";
import { api } from "../api";
import { openTaskPage } from "../lib/router";
import { STATUS, blockStatus } from "../lib/status";
import { cn } from "./ui";

export function FocusDock({
  block, task, onChanged, onFocus, onPause, onDone,
}: {
  block: Block;
  task?: Task;
  onChanged: () => void;
  onFocus: () => void;
  onPause: () => void;
  onDone: () => void;
}) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, []);

  const st = blockStatus(block, new Date(now));
  const color = STATUS[st].color;
  const start = new Date(block.start_at).getTime();
  const end = new Date(block.end_at).getTime();
  const leftMs = Math.max(0, end - now);
  const pct = Math.max(0, Math.min(100, ((now - start) / Math.max(1, end - start)) * 100));
  const mm = String(Math.floor(leftMs / 60_000)).padStart(2, "0");
  const ss = String(Math.floor((leftMs % 60_000) / 1000)).padStart(2, "0");

  const steps = task?.checklist ?? [];
  const nextStep = steps.find((s) => !s.done);
  const doneCount = steps.filter((s) => s.done).length;

  const toggleNextStep = async () => {
    if (!task || !nextStep) return;
    await api(`/tasks/${task.id}`, {
      method: "PATCH",
      json: { checklist: steps.map((x) => (x.id === nextStep.id ? { ...x, done: true } : x)) },
    });
    onChanged();
  };

  return (
    <div
      className="fixed bottom-4 right-4 z-30 w-[calc(100vw-2rem)] max-w-md overflow-hidden rounded-2xl border bg-paper/95 shadow-2xl backdrop-blur-xl"
      style={{
        borderColor: `color-mix(in srgb, ${color} 45%, var(--color-line))`,
        boxShadow: `0 14px 38px -12px rgba(0,0,0,0.65), 0 0 22px -10px ${color}`,
      }}
    >
      <div className="h-[3px] w-full bg-hover">
        <div className="h-full transition-all duration-1000" style={{ width: `${pct}%`, background: color }} />
      </div>
      <div className="flex items-center gap-3 p-3">
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <span className={cn("h-2 w-2 shrink-0 rounded-full", st === "progress" && "animate-pulse")} style={{ background: color }} />
            <span className="text-[10px] font-semibold uppercase tracking-wider" style={{ color }}>{STATUS[st].label}</span>
            <span className="font-mono text-xs font-semibold tabular-nums text-ink">{mm}:{ss}</span>
            {steps.length > 0 && (
              <span className="text-[11px] tabular-nums text-muted">· {doneCount}/{steps.length}</span>
            )}
          </div>
          <button
            onClick={() => block.task_id && openTaskPage(block.task_id)}
            className="mt-0.5 block w-full truncate text-left text-sm font-medium text-ink hover:underline"
          >
            {block.title}
          </button>
          {nextStep && (
            <button
              onClick={() => void toggleNextStep()}
              className="mt-1 flex items-center gap-1.5 text-left text-xs text-muted hover:text-ink"
              title="Mark next step done"
            >
              {nextStep.done ? <CheckCircle2 size={12} className="text-accent" /> : <Circle size={12} />}
              <span className="truncate">Next: {nextStep.title}</span>
            </button>
          )}
        </div>

        <div className="flex shrink-0 items-center gap-1.5">
          {block.status === "planned" && (
            <button
              onClick={() => api(`/blocks/${block.id}/start`, { method: "POST" }).then(onChanged)}
              title="Start block"
              className="grid h-8 w-8 place-items-center rounded-xl text-black transition hover:brightness-110"
              style={{ background: "var(--color-s-progress)" }}
            >
              <Play size={14} />
            </button>
          )}
          {block.status === "active" && block.task_id && (
            <button
              onClick={onPause}
              title="Pause"
              className="grid h-8 w-8 place-items-center rounded-xl border border-line bg-surface-2 text-ink hover:border-s-paused/50"
            >
              <Pause size={14} />
            </button>
          )}
          <button
            onClick={onDone}
            title="Complete block"
            className="grid h-8 w-8 place-items-center rounded-xl border border-line bg-surface-2 text-ink hover:border-s-progress/50"
          >
            <Square size={13} />
          </button>
          <button
            onClick={onFocus}
            title="Full Focus Mode (Esc to exit)"
            className="grid h-8 w-8 place-items-center rounded-xl bg-accent/15 text-accent transition hover:bg-accent hover:text-on-accent"
          >
            <Maximize2 size={14} />
          </button>
        </div>
      </div>
    </div>
  );
}
