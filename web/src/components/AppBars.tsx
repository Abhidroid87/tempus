import { colorFor } from "../lib/color";
import { mins } from "../api";

// ActivityWatch's "Top applications" summary (aw-webui visualizations/summary.ts): one rounded
// bar per item, width relative to the largest, name + duration drawn inside the bar.
export function AppBars({ items, empty = "No data", max = 8, format = (v) => mins(Math.round(v)) }: {
  items: { name: string; minutes: number; hint?: string }[]; empty?: string; max?: number; format?: (v: number) => string;
}) {
  const rows = items.filter((i) => i.minutes > 0).slice(0, max);
  if (!rows.length) return <p className="py-6 text-center text-sm text-muted">{empty}</p>;
  const top = Math.max(...rows.map((r) => r.minutes));
  return (
    <ul className="space-y-1.5">
      {rows.map((r) => (
        <li key={r.name} className="relative h-[46px] overflow-hidden rounded-aw bg-hover" title={r.hint ?? `${r.name} · ${format(r.minutes)}`}>
          <div className="absolute inset-y-0 left-0 rounded-aw" style={{ width: `${(r.minutes / top) * 100}%`, background: colorFor(r.name) }} />
          <div className="relative flex h-full flex-col justify-center px-2.5 text-[rgb(40_44_60)] dark:text-ink">
            <span className="truncate text-[13px] font-medium">{r.name}</span>
            <span className="text-[11px] opacity-75">{format(r.minutes)}</span>
          </div>
        </li>
      ))}
    </ul>
  );
}
