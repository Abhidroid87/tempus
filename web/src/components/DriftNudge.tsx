import { Eye, X } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../api";
import { Button } from "./ui";

// Drift nudge: while a task block runs, check every 2 min (only when the tab is visible) how long
// you've spent in distracting apps. Shown at most ONCE per block; never nags again.
interface Drift { active: boolean; available?: boolean; block_id?: number; task?: string; drift_min?: number; top_app?: string; nudge?: boolean }
const SEEN = "tempus.driftSeen";

export function DriftNudge({ onChanged }: { onChanged: () => void }) {
  const [d, setD] = useState<Drift | null>(null);
  useEffect(() => {
    const check = () => document.visibilityState === "visible" && api<Drift>("/activity/drift").then((r) => {
      if (r.nudge && r.block_id && localStorage.getItem(SEEN) !== String(r.block_id)) setD(r);
    }).catch(() => undefined);
    check();
    const id = setInterval(check, 120_000);
    return () => clearInterval(id);
  }, []);
  if (!d) return null;
  const dismiss = () => { localStorage.setItem(SEEN, String(d.block_id)); setD(null); };
  return (
    <div role="status" className="fixed bottom-4 left-1/2 z-40 flex w-[92vw] max-w-lg -translate-x-1/2 items-start gap-3 rounded-aw border border-goal/60 bg-paper p-3 shadow-xl">
      <Eye size={18} className="mt-0.5 shrink-0 text-goal" />
      <div className="flex-1 text-sm">
        <p><b>{d.drift_min} min</b> in {d.top_app} during “{d.task}”.</p>
        <p className="text-muted">Want to log an honest pause? It helps the planner learn when you drift.</p>
        <div className="mt-2 flex gap-2">
          <Button variant="primary" onClick={() => api(`/blocks/${d.block_id}/pause`, { json: { reason: "lost_focus", resume_mode: "immediate", note: `drift: ${d.top_app}` } }).then(() => { dismiss(); onChanged(); })}>
            Pause (lost focus)
          </Button>
          <Button variant="ghost" onClick={dismiss}>I'm on it</Button>
        </div>
      </div>
      <button aria-label="Dismiss" onClick={dismiss} className="text-muted hover:text-ink"><X size={16} /></button>
    </div>
  );
}
