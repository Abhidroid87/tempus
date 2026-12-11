// TigerBeetle-style building blocks: dot-matrix charts, mono stat figures that count up, and the
// dashboard's space backdrop. Colours come from the theme tokens; motion stops under reduced-motion.
import { useEffect, useRef, useState, type ReactNode } from "react";
import { cn } from "./ui";

/** Animate a number from its previous value to `value`. */
export function useCountUp(value: number, ms = 900): number {
  const [shown, setShown] = useState(value);
  const from = useRef(value);
  useEffect(() => {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) { setShown(value); from.current = value; return; }
    const start = performance.now(), a = from.current;
    let raf = 0;
    const step = (t: number) => {
      const p = Math.min(1, (t - start) / ms);
      const v = a + (value - a) * (1 - Math.pow(1 - p, 3));
      setShown(v);
      if (p < 1) raf = requestAnimationFrame(step); else from.current = value;
    };
    raf = requestAnimationFrame(step);
    return () => { cancelAnimationFrame(raf); from.current = value; };
  }, [value, ms]);
  return shown;
}

/** A big mono number with a small uppercase label, like TigerBeetle's "100ms P100 latency". */
export function Figure({ value, format, label, sub, color, className }: {
  value: number; format?: (v: number) => string; label: string; sub?: ReactNode; color?: string; className?: string;
}) {
  const v = useCountUp(value);
  return (
    <div className={cn("min-w-0", className)}>
      <p className="tb-figure truncate text-2xl leading-none text-ink" style={color ? { color } : undefined}>
        {format ? format(v) : Math.round(v).toLocaleString()}
      </p>
      <p className="tb-label mt-1.5 truncate">{label}</p>
      {sub && <p className="mt-0.5 truncate text-[10.5px] text-muted">{sub}</p>}
    </div>
  );
}

export interface DotSeg { value: number; color: string; label?: string }

/** Vertical dot columns: each column fills from the bottom with its segments (1 dot = `unit`). */
export function DotColumns({ columns, rows = 12, unit, dot = 7, gap = 3, highlight, className }: {
  columns: { key: string; label: string; segs: DotSeg[]; title?: string }[];
  rows?: number; unit: number; dot?: number; gap?: number; highlight?: string; className?: string;
}) {
  return (
    <div className={cn("flex items-end justify-between gap-2", className)}>
      {columns.map((c, ci) => {
        const fills: string[] = [];
        c.segs.forEach((s) => { for (let i = 0; i < Math.round(s.value / unit) && fills.length < rows; i++) fills.push(s.color); });
        return (
          <div key={c.key} className="flex flex-1 flex-col items-center gap-1.5" title={c.title}>
            <div className="flex flex-col-reverse" style={{ gap }}>
              {Array.from({ length: rows }, (_, r) => (
                <span key={r} className={cn("tb-dot block", fills[r] && "on")}
                  style={{ width: dot, height: dot, background: fills[r], animationDelay: fills[r] ? `${ci * 45 + r * 28}ms` : undefined }} />
              ))}
            </div>
            <span className={cn("font-mono text-[9.5px] uppercase tracking-wider", highlight === c.key ? "font-semibold text-accent" : "text-muted")}>
              {c.label}
            </span>
          </div>
        );
      })}
    </div>
  );
}

/** A single row of dots split by share, e.g. time per life area (one dot ≈ 1/`count` of the total). */
export function DotShare({ segs, count = 48, dot = 6, gap = 3 }: { segs: DotSeg[]; count?: number; dot?: number; gap?: number }) {
  const total = segs.reduce((a, s) => a + s.value, 0);
  const dots: { color: string; label?: string }[] = [];
  if (total > 0) {
    let acc = 0;
    segs.forEach((s) => {
      acc += s.value;
      while (dots.length < Math.round((acc / total) * count)) dots.push({ color: s.color, label: s.label });
    });
  }
  return (
    <div className="flex flex-wrap" style={{ gap }}>
      {Array.from({ length: count }, (_, i) => (
        <span key={i} title={dots[i]?.label} className={cn("tb-dot block", dots[i] && "on")}
          style={{ width: dot, height: dot, background: dots[i]?.color, animationDelay: `${i * 14}ms` }} />
      ))}
    </div>
  );
}

/** A faint starfield behind a chat (with the odd shooting star). Low contrast so text stays easy to read. */
export function ChatStars() {
  return (
    <div className="chat-stars" aria-hidden>
      <div className="space-stars s1" />
      <div className="space-stars s2" />
      <div className="space-stars s3" />
      <span className="shooting-star" style={{ right: "18%", top: "12%", animationDuration: "15s" }} />
      <span className="shooting-star" style={{ right: "55%", top: "30%", animationDelay: "-7s", animationDuration: "21s" }} />
    </div>
  );
}

/** Fixed space scene behind the dashboard: drifting stars, nebula light, an eclipsed planet, a dot field. */
export function SpaceBackdrop() {
  return (
    <div className="space-backdrop" aria-hidden>
      <div className="space-nebula" style={{ left: "-8%", top: "-12%", width: 520, height: 420, background: "radial-gradient(closest-side, rgba(147,253,181,.16), transparent)" }} />
      <div className="space-nebula" style={{ right: "-6%", top: "18%", width: 600, height: 520, background: "radial-gradient(closest-side, rgba(158,140,252,.14), transparent)", animationDelay: "-8s" }} />
      <div className="space-nebula" style={{ left: "30%", bottom: "-20%", width: 700, height: 460, background: "radial-gradient(closest-side, rgba(255,99,156,.09), transparent)", animationDelay: "-14s" }} />
      <div className="space-dots" />
      <div className="space-stars s1" />
      <div className="space-stars s2" />
      <div className="space-stars s3" />
      <span className="shooting-star" style={{ right: "12%", top: "14%" }} />
      <span className="shooting-star" style={{ right: "46%", top: "6%", animationDelay: "-6s", animationDuration: "17s" }} />
      {/* Eclipsed planet, top right */}
      <svg className="absolute -right-24 -top-28 h-[440px] w-[440px] opacity-90" viewBox="0 0 440 440">
        <defs>
          <radialGradient id="sp-corona" cx="50%" cy="50%" r="50%">
            <stop offset="0%" stopColor="#ffa55c" stopOpacity="0.9" />
            <stop offset="42%" stopColor="#ffa55c" stopOpacity="0.55" />
            <stop offset="62%" stopColor="#ff0000" stopOpacity="0.2" />
            <stop offset="100%" stopColor="#ff0000" stopOpacity="0" />
          </radialGradient>
          <radialGradient id="sp-planet" cx="38%" cy="30%" r="75%">
            <stop offset="0%" stopColor="#1c1406" />
            <stop offset="65%" stopColor="#050403" />
            <stop offset="100%" stopColor="#000" />
          </radialGradient>
        </defs>
        <g className="planet-corona" style={{ transformBox: "fill-box" }}>
          <circle cx="220" cy="220" r="170" fill="url(#sp-corona)" />
        </g>
        <circle cx="220" cy="220" r="96" fill="url(#sp-planet)" />
        <circle cx="220" cy="220" r="96" fill="none" stroke="#ffd29a" strokeOpacity="0.55" strokeWidth="1.2" />
        <g className="planet-orbit" style={{ transformBox: "view-box", transformOrigin: "220px 220px" }}>
          <ellipse cx="220" cy="220" rx="150" ry="150" fill="none" stroke="rgba(255,255,255,0.08)" strokeDasharray="2 6" />
          <circle cx="370" cy="220" r="3.5" fill="#93fdb5" />
          <circle cx="370" cy="220" r="9" fill="#93fdb5" opacity="0.15" />
        </g>
      </svg>
    </div>
  );
}
