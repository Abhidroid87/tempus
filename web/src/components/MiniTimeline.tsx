import { hm } from "../api";
import { areaColor } from "../lib/areas";

export interface Preview { day: string; before: Seg[]; after: Seg[] }
interface Seg { start_at: string; end_at: string; title: string; new: boolean }

// Before/after strip of the day a proposal lands on: grey = what's already there, colour = the new part.
export function MiniTimeline({ preview, area }: { preview: Preview; area?: string | null }) {
  const all = [...preview.before, ...preview.after];
  if (!all.length) return null;
  const t = (s: string) => new Date(s).getTime();
  const lo = Math.min(...all.map((x) => t(x.start_at))) - 15 * 60e3;
  const hi = Math.max(...all.map((x) => t(x.end_at))) + 15 * 60e3;
  const pos = (x: Seg) => ({ left: `${((t(x.start_at) - lo) / (hi - lo)) * 100}%`, width: `${Math.max(1.5, ((t(x.end_at) - t(x.start_at)) / (hi - lo)) * 100)}%` });
  const row = (label: string, segs: Seg[]) => (
    <div className="flex items-center gap-2">
      <span className="w-10 shrink-0 text-[10px] uppercase tracking-wide text-muted">{label}</span>
      <div className="relative h-3.5 flex-1 rounded bg-wash">
        {segs.map((x, i) => (
          <span key={i} title={`${hm(x.start_at)}–${hm(x.end_at)} ${x.title}`} className={x.new ? "rise absolute top-0 h-full rounded" : "absolute top-0 h-full rounded bg-line"}
            style={{ ...pos(x), ...(x.new ? { background: areaColor(area) } : {}) }} />
        ))}
      </div>
    </div>
  );
  const first = preview.after.find((x) => x.new);
  return (
    <div className="space-y-1">
      {row("now", preview.before)}
      {row("after", preview.after)}
      <p className="text-[11px] text-muted">
        {new Date(`${preview.day}T12:00:00`).toLocaleDateString([], { weekday: "long" })}
        {first ? ` · lands ${hm(first.start_at)}–${hm(first.end_at)}` : ""}
      </p>
    </div>
  );
}
