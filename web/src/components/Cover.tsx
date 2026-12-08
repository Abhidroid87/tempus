import { areaColor } from "../lib/areas";

// A cover generated from the title and life area: same title, same picture, no downloads.
// Soft overlapping shapes in the area's colour over a light tint of it.
function hash(s: string) {
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) h = Math.imul(h ^ s.charCodeAt(i), 16777619);
  return () => { h = Math.imul(h ^ (h >>> 15), 2246822507); h = Math.imul(h ^ (h >>> 13), 3266489909); return ((h ^= h >>> 16) >>> 0) / 4294967296; };
}

export function Cover({ title, area, className = "h-28" }: { title: string; area?: string | null; className?: string }) {
  const r = hash(title || "tempus");
  const c = areaColor(area);
  const shapes = Array.from({ length: 5 }, (_, i) => ({
    cx: 8 + r() * 84, cy: 10 + r() * 80, rad: 14 + r() * 26, o: 0.18 + r() * 0.35, kind: i % 3,
  }));
  const wave = 40 + r() * 30;
  return (
    <div className={`relative w-full overflow-hidden rounded-xl ${className}`} style={{ background: `color-mix(in srgb, ${c} 14%, var(--color-paper))` }} aria-hidden>
      <svg viewBox="0 0 100 100" preserveAspectRatio="none" className="absolute inset-0 h-full w-full">
        {shapes.map((s, i) => s.kind === 2
          ? <rect key={i} x={s.cx - s.rad / 2} y={s.cy - s.rad / 2} width={s.rad} height={s.rad} rx={s.rad / 3} fill={c} opacity={s.o} transform={`rotate(${r() * 60} ${s.cx} ${s.cy})`} />
          : <circle key={i} cx={s.cx} cy={s.cy} r={s.rad / (s.kind ? 2 : 1.4)} fill={c} opacity={s.o} />)}
        <path d={`M0 ${wave} C 30 ${wave - 18}, 60 ${wave + 18}, 100 ${wave - 6} L100 100 L0 100 Z`} fill={c} opacity={0.16} />
      </svg>
    </div>
  );
}
