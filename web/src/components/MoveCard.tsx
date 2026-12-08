import { CalendarClock } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../api";
import { Button, Card, cn } from "./ui";

interface Slot { start_at: string; end_at: string; label: string }
interface Check { free: boolean; needs_confirm: boolean; can_move: boolean; message: string; alternatives: Slot[]; summary?: string }

// Move a task, negotiated: free slots that fit, or any time you pick; if something's there, Tempus says
// what and why it matters and asks before moving it. Nothing changes until you confirm.
export function MoveCard({ taskId, onMoved }: { taskId: number; onMoved: () => void }) {
  const [slots, setSlots] = useState<Slot[]>([]);
  const [pick, setPick] = useState("");
  const [check, setCheck] = useState<Check | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { api<Slot[]>(`/tasks/${taskId}/slots`).then(setSlots).catch(() => undefined); }, [taskId, done]);
  const ask = (start: string) => {
    setPick(start); setDone(null); setBusy(true);
    api<Check>(`/tasks/${taskId}/reschedule`, { json: { start } }).then((c) => {
      if (c.free) return go(start);
      setCheck(c);
    }).finally(() => setBusy(false));
  };
  const go = (start: string) => {
    setBusy(true);
    return api<Check>(`/tasks/${taskId}/reschedule`, { json: { start, confirm: true } })
      .then((r) => { setDone(r.summary ?? "Moved."); setCheck(null); onMoved(); }).finally(() => setBusy(false));
  };
  return (
    <Card className="space-y-2.5 p-4 text-sm">
      <p className="flex items-center gap-1.5 text-xs font-medium uppercase tracking-wide text-muted"><CalendarClock size={12} /> Move it</p>
      {slots.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {slots.map((s) => (
            <button key={s.start_at} disabled={busy} onClick={() => ask(s.start_at)}
              className={cn("rounded-full border px-2.5 py-1 text-xs transition hover:border-accent hover:text-accent", pick === s.start_at ? "border-accent text-accent" : "border-line")}>
              {s.label}
            </button>
          ))}
        </div>
      )}
      <div className="flex gap-2">
        <input type="datetime-local" className="flex-1 rounded-xl border border-line bg-paper px-2.5 py-1.5 text-sm outline-none focus:border-accent"
          onChange={(e) => e.target.value && setPick(new Date(e.target.value).toISOString())} />
        <Button size="sm" disabled={!pick || busy} onClick={() => ask(pick)}>Check</Button>
      </div>
      {check && (
        <div className="rise space-y-2 rounded-xl border border-tier1/30 bg-tier1/5 p-3">
          <p>{check.message}</p>
          <div className="flex flex-wrap gap-2">
            {check.can_move && <Button size="sm" variant="primary" disabled={busy} onClick={() => go(pick)}>Yes, move the rest</Button>}
            {check.alternatives.slice(0, 3).map((a) => (
              <Button key={a.start_at} size="sm" variant="soft" disabled={busy} onClick={() => go(a.start_at)}>{a.label} (free)</Button>
            ))}
            <Button size="sm" variant="ghost" onClick={() => setCheck(null)}>Cancel</Button>
          </div>
        </div>
      )}
      {done && <p className="text-xs text-muted">{done}</p>}
    </Card>
  );
}
