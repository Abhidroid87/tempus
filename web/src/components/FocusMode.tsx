import { Minimize2, Pause, Square } from "lucide-react";
import { useEffect, useState } from "react";
import type { Block, TaskDetail } from "../api";
import { hm } from "../api";
import { Button } from "./ui";

// Focus mode after super-productivity's focus overlay (MIT): the task row on top, a progress
// ring clock for the running block in the middle (the classic r=15.9155 path, circumference 100),
// and only the two actions that matter. Esc leaves; nothing else on screen.
export function FocusMode({ block, task, onExit, onPause, onComplete }: {
  block: Block; task: TaskDetail | null; onExit: () => void; onPause: () => void; onComplete: () => void;
}) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => { const id = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(id); }, []);
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if (e.key === "Escape") onExit(); };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onExit]);
  const start = new Date(block.start_at).getTime(), end = new Date(block.end_at).getTime();
  const pct = Math.max(0, Math.min(100, ((now - start) / (end - start)) * 100));
  const left = Math.max(0, end - now);
  const mm = String(Math.floor(left / 60000)).padStart(2, "0"), ss = String(Math.floor((left % 60000) / 1000)).padStart(2, "0");
  const running = block.status === "active";
  return (
    <div className="fixed inset-0 z-50 flex flex-col items-center justify-center gap-8 bg-wash p-6">
      <button onClick={onExit} className="absolute right-5 top-5 flex items-center gap-1 text-sm text-muted hover:text-ink"><Minimize2 size={16} /> Exit focus (Esc)</button>
      <div className="max-w-xl text-center">
        <p className="text-xs uppercase tracking-widest text-muted">{running ? "Focusing on" : "Up next"}</p>
        <h1 className="mt-1 text-3xl">{block.title}</h1>
        {(task?.why || block.why) && <p className="mt-2 text-muted">{task?.why || block.why}</p>}
      </div>
      <div className="relative h-72 w-72">
        <svg viewBox="0 0 36 36" className="h-full w-full -rotate-90">
          <path d="M18 2.0845 a 15.9155 15.9155 0 0 1 0 31.831 a 15.9155 15.9155 0 0 1 0 -31.831" fill="none" stroke="var(--color-line)" strokeWidth="1.6" />
          <path d="M18 2.0845 a 15.9155 15.9155 0 0 1 0 31.831 a 15.9155 15.9155 0 0 1 0 -31.831" fill="none" stroke="var(--color-accent)"
            strokeWidth="1.6" strokeLinecap="round" strokeDasharray={`${pct}, 100`} />
        </svg>
        <div className="absolute inset-0 flex flex-col items-center justify-center">
          <span className="font-display text-6xl tabular-nums">{mm}:{ss}</span>
          <span className="text-sm text-muted">left · {hm(block.start_at)}–{hm(block.end_at)}</span>
        </div>
      </div>
      {task && task.checklist.length > 0 && (
        <p className="text-sm text-muted">{task.checklist.filter((c) => c.done).length}/{task.checklist.length} subtasks done</p>
      )}
      <div className="flex gap-3">
        {running && block.task_id && <Button onClick={onPause}><Pause size={14} /> Pause</Button>}
        <Button variant="primary" onClick={onComplete}><Square size={14} /> Complete</Button>
      </div>
    </div>
  );
}
