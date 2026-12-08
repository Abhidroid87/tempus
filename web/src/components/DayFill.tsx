import { CalendarPlus } from "lucide-react";
import { useState } from "react";
import { api, hm, mins } from "../api";
import { Button, Dialog, ErrorText, cn } from "./ui";

// Anti-idle day strategy: what Tempus would put in your empty hours and why. You tick, resize,
// and only then lock. New items are Tier 3, so they never push your real work.
export interface DayFillItem {
  key: string; title: string; minutes: number; source: "backlog" | "journal" | "profile"; why: string;
  start_at: string; planned_start: string | null; gap_start: string; gap_end: string; task_id?: number; accepted?: boolean;
}
export interface DayFillProposal { free_min: number; fill_min: number; items: DayFillItem[]; reasons: string[] }
const SOURCE = { backlog: "backlog", journal: "journal", profile: "profile" };

export function DayFill({ proposal, onDone, compact }: { proposal: DayFillProposal; onDone: () => void; compact?: boolean }) {
  const [items, setItems] = useState(proposal.items.map((i) => ({ ...i, accepted: true })));
  const [state, setState] = useState<"ask" | "busy" | "done" | "skipped">("ask");
  const [error, setError] = useState<string | null>(null);
  if (!proposal.items.length) return null;
  if (state === "done") return <p className="mt-2 text-xs text-muted">Your day is filled ✓</p>;
  if (state === "skipped") return <p className="mt-2 text-xs text-muted">Left your free time free.</p>;
  const kept = items.filter((i) => i.accepted);
  return (
    <div className={cn("space-y-2", compact ? "mt-2 text-xs" : "text-sm")}>
      <p className="font-medium">Your day still has {mins(proposal.free_min)} free. Want me to use it?</p>
      <ul className="list-disc space-y-0.5 pl-4 text-muted">{proposal.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
      <ul className="space-y-1.5">
        {items.map((i, n) => (
          <li key={i.key} className={cn("flex items-start gap-2 rounded-aw border bg-paper p-2", i.accepted ? "border-accent/50" : "border-line opacity-60")}>
            <input type="checkbox" checked={i.accepted} onChange={() => setItems(items.map((x, k) => (k === n ? { ...x, accepted: !x.accepted } : x)))} className="mt-1" />
            <div className="min-w-0 flex-1">
              <p className="font-medium">{i.title}</p>
              <p className="text-muted">{i.planned_start ? `${new Date(i.planned_start).toLocaleDateString([], { weekday: "short" })} ${hm(i.planned_start)}` : "no slot found"} · from your {SOURCE[i.source]} · {i.why}</p>
            </div>
            <label className="shrink-0 text-muted">
              <input type="number" min={10} step={5} value={i.minutes} className="w-14 rounded-aw border border-line bg-paper px-1 py-0.5 text-right"
                onChange={(e) => setItems(items.map((x, k) => (k === n ? { ...x, minutes: Number(e.target.value) } : x)))} /> min
            </label>
          </li>
        ))}
      </ul>
      <ErrorText error={error} />
      <div className="flex gap-2">
        <Button variant="primary" disabled={!kept.length || state === "busy"} onClick={async () => {
          setState("busy"); setError(null);
          try { await api("/day-fill/confirm", { json: { items } }); setState("done"); onDone(); } catch (e) { setError((e as Error).message); setState("ask"); }
        }}><CalendarPlus size={14} /> Lock {kept.length} into today</Button>
        <Button variant="ghost" onClick={() => setState("skipped")}>Keep my free time free</Button>
      </div>
    </div>
  );
}

export function DayFillDialog({ open, onClose, onDone }: { open: boolean; onClose: () => void; onDone: () => void }) {
  const [p, setP] = useState<DayFillProposal | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(false);
  if (open && !loaded) {
    setLoaded(true);
    api<DayFillProposal>("/day-fill/propose", { method: "POST" }).then(setP).catch((e) => setError(e.message));
  }
  return (
    <Dialog open={open} onOpenChange={(o) => { if (!o) { onClose(); setLoaded(false); setP(null); } }} title="Fill my free time" wide>
      {!p && !error && <p className="text-sm text-muted">Looking at your hours, backlog, journals and profile…</p>}
      {p && p.items.length === 0 && <p className="text-sm text-muted">Nothing to fill: your available hours are already planned (or your profile has no hours yet).</p>}
      {p && <DayFill proposal={p} onDone={() => { onDone(); onClose(); setLoaded(false); }} />}
      <ErrorText error={error} />
    </Dialog>
  );
}
