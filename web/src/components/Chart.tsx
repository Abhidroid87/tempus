import { useEffect, useRef } from "react";
import uPlot from "uplot";
import "uplot/dist/uPlot.min.css";

// Thin uPlot wrapper: re-creates the plot when data/options change and follows the container width.
export function Chart({ data, opts, height = 200 }: { data: uPlot.AlignedData; opts: Omit<uPlot.Options, "width" | "height">; height?: number }) {
  const host = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!host.current) return;
    const el = host.current;
    const plot = new uPlot({ ...opts, width: el.clientWidth || 600, height }, data, el);
    const ro = new ResizeObserver(() => plot.setSize({ width: el.clientWidth, height }));
    ro.observe(el);
    return () => { ro.disconnect(); plot.destroy(); };
  }, [data, opts, height]);
  return <div ref={host} className="w-full" />;
}

export const css = (name: string) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
export const axis = (): uPlot.Axis => ({ stroke: css("--color-muted"), grid: { stroke: css("--color-line"), width: 1 }, ticks: { stroke: css("--color-line") } });
