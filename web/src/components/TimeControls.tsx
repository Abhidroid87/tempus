import { AlarmClock, Pin } from "lucide-react";
import { cn } from "./ui";

export const PRIORITIES: { value: number; key: "normal" | "high" | "critical"; label: string }[] = [
  { value: 3, key: "normal", label: "Normal" }, { value: 4, key: "high", label: "High" }, { value: 5, key: "critical", label: "Must happen" },
];
const REMIND = [null, 5, 10, 15, 30, 60];
const toLocal = (iso?: string | null) => (iso ? (iso.length <= 16 ? iso : new Date(new Date(iso).getTime() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 16)) : "");

// "When" you decide: let Tempus pick, or set it yourself; "Fixed" pins it like a meeting (others move).
export function WhenPicker({ startAt, fixed, onChange }: {
  startAt: string | null | undefined; fixed: boolean; onChange: (v: { start_at: string | null; fixed: boolean }) => void;
}) {
  const own = !!startAt;
  return (
    <div className="space-y-2">
      <div className="flex rounded-xl bg-wash p-0.5 text-xs">
        <button type="button" onClick={() => onChange({ start_at: null, fixed: false })}
          className={cn("flex-1 rounded-lg px-2 py-1", !own ? "bg-paper font-medium shadow-sm" : "text-muted")}>Tempus picks the time</button>
        <button type="button" onClick={() => onChange({ start_at: toLocal(new Date(Date.now() + 3600e3).toISOString()).slice(0, 14) + "00", fixed })}
          className={cn("flex-1 rounded-lg px-2 py-1", own ? "bg-paper font-medium shadow-sm" : "text-muted")}>I'll set it</button>
      </div>
      {own && (
        <div className="flex flex-wrap items-center gap-2">
          <input type="datetime-local" value={toLocal(startAt)} onChange={(e) => onChange({ start_at: e.target.value || null, fixed })}
            className="rounded-xl border border-line bg-paper px-2.5 py-1.5 text-sm outline-none focus:border-accent" />
          <label className={cn("flex cursor-pointer items-center gap-1.5 rounded-xl border px-2.5 py-1.5 text-xs transition",
            fixed ? "border-accent bg-accent/10 text-accent" : "border-line text-muted")}>
            <input type="checkbox" className="sr-only" checked={fixed} onChange={(e) => onChange({ start_at: startAt ?? null, fixed: e.target.checked })} />
            <Pin size={12} /> Fixed time (meeting): keep it exactly, move the rest
          </label>
        </div>
      )}
    </div>
  );
}

export function PriorityPicker({ value, onChange }: { value: number; onChange: (v: number) => void }) {
  return (
    <div className="flex gap-1" role="radiogroup" aria-label="Priority">
      {PRIORITIES.map((p) => (
        <button key={p.value} type="button" role="radio" aria-checked={value === p.value} onClick={() => onChange(p.value)}
          className={cn("rounded-full border px-2.5 py-0.5 text-xs transition",
            value === p.value ? (p.value === 5 ? "border-tier1 bg-tier1 text-on-accent" : "border-accent bg-accent text-on-accent") : "border-line text-muted hover:bg-hover")}>
          {p.label}
        </button>
      ))}
    </div>
  );
}

export function ReminderPicker({ minutes, alarm, onChange }: {
  minutes: number | null | undefined; alarm: boolean; onChange: (v: { remind_min: number | null; alarm: boolean }) => void;
}) {
  return (
    <div className="flex flex-wrap items-center gap-2 text-xs">
      <AlarmClock size={13} className="text-muted" />
      <select value={minutes ?? ""} onChange={(e) => onChange({ remind_min: e.target.value ? Number(e.target.value) : null, alarm })}
        className="rounded-lg border border-line bg-paper px-2 py-1 outline-none focus:border-accent">
        {REMIND.map((m) => <option key={m ?? "none"} value={m ?? ""}>{m ? `Remind ${m} min before` : "No reminder"}</option>)}
      </select>
      {minutes != null && (
        <label className="flex items-center gap-1 text-muted">
          <input type="checkbox" checked={alarm} onChange={(e) => onChange({ remind_min: minutes, alarm: e.target.checked })} /> ring like an alarm (phone)
        </label>
      )}
    </div>
  );
}
