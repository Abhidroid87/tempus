import { AREAS, AREA_LABEL, areaColor, areaOf } from "../lib/areas";
import { cn } from "./ui";

export function AreaChip({ area, className }: { area?: string | null; className?: string }) {
  const a = areaOf(area);
  return (
    <span className={cn("inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-xs font-medium", className)}
      style={{ background: `color-mix(in srgb, ${areaColor(a)} 15%, transparent)`, color: areaColor(a) }}>
      <span className="h-2 w-2 rounded-full" style={{ background: areaColor(a) }} />{AREA_LABEL[a]}
    </span>
  );
}

// Change the life area in one tap (the AI suggests one; you have the last word).
export function AreaPicker({ area, onChange }: { area?: string | null; onChange: (a: string) => void }) {
  const cur = areaOf(area);
  return (
    <div className="flex flex-wrap gap-1" role="radiogroup" aria-label="Life area">
      {AREAS.map((a) => (
        <button key={a} role="radio" aria-checked={a === cur} onClick={() => onChange(a)}
          className={cn("rounded-full border px-2 py-0.5 text-xs transition", a === cur ? "text-paper" : "border-line text-muted hover:bg-hover")}
          style={a === cur ? { background: areaColor(a), borderColor: areaColor(a) } : undefined}>
          {AREA_LABEL[a]}
        </button>
      ))}
    </div>
  );
}
