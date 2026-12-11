import { CalendarDays, ChevronLeft, ChevronRight } from "lucide-react";
import { addDays, isoDay } from "../lib/router";
import { cn } from "./ui";

// aw-webui's Activity period controls: [‹] [date] [›] + Today (+ optional Day/Week toggle).
export function PeriodNav({ day, onDay, step = 1, mode, onMode }: {
  day: string; onDay: (d: string) => void; step?: number;
  mode?: "day" | "week"; onMode?: (m: "day" | "week") => void;
}) {
  const today = isoDay(new Date());
  return (
    <div className="flex flex-wrap items-center gap-2">
      {mode && onMode && (
        <div className="flex overflow-hidden rounded-aw border border-line bg-paper text-sm">
          {(["day", "week"] as const).map((m) => (
            <button key={m} onClick={() => onMode(m)} className={cn("px-3 py-1 capitalize", mode === m ? "bg-accent text-on-accent" : "hover:bg-hover")}>{m}</button>
          ))}
        </div>
      )}
      <div className="flex items-stretch overflow-hidden rounded-aw border border-line bg-paper text-sm">
        <button aria-label="Previous" className="px-2 hover:bg-hover" onClick={() => onDay(addDays(day, -step))}><ChevronLeft size={16} /></button>
        <label className="flex items-center gap-1.5 border-x border-line px-2">
          <CalendarDays size={14} className="text-muted" />
          <input type="date" value={day} onChange={(e) => e.target.value && onDay(e.target.value)} className="bg-transparent py-1 outline-none" />
        </label>
        <button aria-label="Next" className="px-2 hover:bg-hover" onClick={() => onDay(addDays(day, step))}><ChevronRight size={16} /></button>
      </div>
      <button disabled={day === today} onClick={() => onDay(today)} className="rounded-aw border border-line bg-paper px-3 py-1 text-sm hover:bg-hover disabled:opacity-40">Today</button>
    </div>
  );
}
