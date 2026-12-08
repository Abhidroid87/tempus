import { useEffect, useState } from "react";

// A small celebratory burst (finishing a step or a block). Purely decorative; hidden for reduced motion.
export function Burst({ trigger, color = "var(--color-accent)" }: { trigger: number; color?: string }) {
  const [dots, setDots] = useState<{ id: number; dx: number; dy: number; c: string }[]>([]);
  useEffect(() => {
    if (!trigger) return;
    const palette = [color, "var(--color-a-health)", "var(--color-a-learning)", "var(--color-a-home)"];
    setDots(Array.from({ length: 12 }, (_, i) => {
      const a = (i / 12) * Math.PI * 2;
      return { id: trigger * 100 + i, dx: Math.cos(a) * (22 + (i % 3) * 8), dy: Math.sin(a) * (22 + (i % 3) * 8), c: palette[i % palette.length] };
    }));
    const t = setTimeout(() => setDots([]), 700);
    return () => clearTimeout(t);
  }, [trigger, color]);
  return (
    <span className="pointer-events-none absolute inset-0 flex items-center justify-center" aria-hidden>
      {dots.map((d) => (
        <span key={d.id} className="burst-dot" style={{ background: d.c, ["--dx" as string]: `${d.dx}px`, ["--dy" as string]: `${d.dy}px` }} />
      ))}
    </span>
  );
}
