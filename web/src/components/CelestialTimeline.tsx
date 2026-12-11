import {
  Activity, ArrowUpRight, CheckCircle2, Clock, Crosshair, ListOrdered,
  BarChart3, Maximize2, Pause, Play, Plus, Sparkles, X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ActivityDay, Block, Task } from "../api";
import { api, hm, hourLabel, mins } from "../api";
import { AREA_LABEL, areaColor, areaOf } from "../lib/areas";
import { openGoalPage, openTaskPage } from "../lib/router";
import { STATUS, blockStatus, tint, type Status } from "../lib/status";
import { DotShare, Figure } from "./tb";
import { cn } from "./ui";

type ScaleMode = "focus" | "workday" | "am" | "pm";

interface PlacedBlock {
  block: Block;
  startHour: number;
  endHour: number;
  lane: number;
  lanes: number;
}

interface FreeGap {
  startHour: number;
  endHour: number;
  minutes: number;
}

// 12-hour clock: "2:30 PM"
const fmtHour = (h: number) => {
  const wrapped = ((h % 24) + 24) % 24;
  let hh = Math.floor(wrapped);
  let mm = Math.round((wrapped - hh) * 60);
  if (mm === 60) { hh = (hh + 1) % 24; mm = 0; }
  return `${hh % 12 === 0 ? 12 : hh % 12}:${String(mm).padStart(2, "0")} ${hh < 12 ? "AM" : "PM"}`;
};

const toLocalHour = (iso: string, dayStartMs: number) => (new Date(iso).getTime() - dayStartMs) / 3_600_000;

function layoutLanes(blocks: Block[], dayStartMs: number): { placed: PlacedBlock[]; maxLanes: number } {
  const work = blocks
    .filter((b) => b.kind !== "routine" && b.status !== "superseded")
    .map((block) => ({
      block,
      startHour: Math.max(0, toLocalHour(block.start_at, dayStartMs)),
      endHour: Math.min(24, toLocalHour(block.end_at, dayStartMs)),
    }))
    .filter((x) => x.endHour > 0 && x.startHour < 24 && x.endHour > x.startHour)
    .sort((a, b) => a.startHour - b.startHour);

  const placed: PlacedBlock[] = [];
  let cluster: PlacedBlock[] = [];
  let clusterEnd = -1;
  const laneEnds: number[] = [];

  const flush = () => {
    const n = Math.max(1, ...cluster.map((c) => c.lane + 1));
    cluster.forEach((c) => { c.lanes = n; });
    cluster = [];
    laneEnds.length = 0;
  };

  for (const item of work) {
    if (item.startHour >= clusterEnd - 0.001) flush();
    let lane = laneEnds.findIndex((e) => e <= item.startHour + 0.001);
    if (lane < 0) {
      lane = laneEnds.length;
      laneEnds.push(item.endHour);
    } else {
      laneEnds[lane] = item.endHour;
    }
    const p: PlacedBlock = { ...item, lane, lanes: 1 };
    cluster.push(p);
    placed.push(p);
    clusterEnd = Math.max(clusterEnd, item.endHour);
  }
  flush();
  return { placed, maxLanes: Math.max(1, ...placed.map((p) => p.lanes)) };
}

function findFreeGaps(placed: PlacedBlock[], minHour: number, maxHour: number): FreeGap[] {
  const busy = placed
    .map((p) => [Math.max(minHour, p.startHour), Math.min(maxHour, p.endHour)] as [number, number])
    .filter(([s, e]) => e > s)
    .sort((a, b) => a[0] - b[0]);

  const merged: [number, number][] = [];
  for (const [s, e] of busy) {
    if (!merged.length || s > merged[merged.length - 1][1]) merged.push([s, e]);
    else merged[merged.length - 1][1] = Math.max(merged[merged.length - 1][1], e);
  }

  const gaps: FreeGap[] = [];
  let cursor = minHour;
  for (const [s, e] of merged) {
    if (s - cursor >= 0.4) gaps.push({ startHour: cursor, endHour: s, minutes: Math.round((s - cursor) * 60) });
    cursor = Math.max(cursor, e);
  }
  if (maxHour - cursor >= 0.4) gaps.push({ startHour: cursor, endHour: maxHour, minutes: Math.round((maxHour - cursor) * 60) });
  return gaps;
}

const SCALE_CFG: Record<ScaleMode, { label: string; minH: number; maxH: number; pxPerHr: number }> = {
  focus: { label: "Detail", minH: 0, maxH: 24, pxPerHr: 185 },
  workday: { label: "Day (6 AM–11 PM)", minH: 6, maxH: 23, pxPerHr: 112 },
  am: { label: "AM", minH: 0, maxH: 12, pxPerHr: 110 },
  pm: { label: "PM", minH: 12, maxH: 24, pxPerHr: 110 },
};

export function CelestialTimeline({
  blocks, tasks, activity, onChanged, onFocus, onPauseBlock, onCompleteBlock, onFillGap,
}: {
  blocks: Block[];
  tasks: Record<number, Task>;
  activity: ActivityDay | null;
  onChanged: () => void;
  onFocus: () => void;
  onPauseBlock: (b: Block) => void;
  onCompleteBlock: (b: Block) => void;
  onFillGap: (hint?: string) => void;
}) {
  const [now, setNow] = useState(() => new Date());
  const [scale, setScale] = useState<ScaleMode>(() => (new Date().getHours() < 12 ? "am" : "pm"));
  const [showActual, setShowActual] = useState(false);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [hoverHour, setHoverHour] = useState<number | null>(null);
  const [showStats, setShowStats] = useState(true);
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const id = setInterval(() => { setNow(new Date()); }, 15_000);
    return () => { clearInterval(id); };
  }, []);

  const dayStartMs = useMemo(() => {
    const d = new Date(now);
    d.setHours(0, 0, 0, 0);
    return d.getTime();
  }, [now]);

  const nowHour = now.getHours() + now.getMinutes() / 60 + now.getSeconds() / 3600;
  const cfg = SCALE_CFG[scale];
  const span = cfg.maxH - cfg.minH;
  const totalWidth = Math.max(640, span * cfg.pxPerHr);
  const xOf = (h: number) => ((h - cfg.minH) / span) * totalWidth;

  const { placed, maxLanes } = useMemo(() => layoutLanes(blocks, dayStartMs), [blocks, dayStartMs]);
  const routines = useMemo(
    () => blocks.filter((b) => b.kind === "routine" && b.status !== "superseded"),
    [blocks],
  );
  const freeGaps = useMemo(
    () => findFreeGaps(placed, Math.max(nowHour, cfg.minH), Math.min(23, cfg.maxH)),
    [placed, nowHour, cfg.minH, cfg.maxH],
  );

  const stats = useMemo(() => dayStats(placed, routines, activity, now, dayStartMs, freeGaps), [placed, routines, activity, now, dayStartMs, freeGaps]);

  // Identify running task and upcoming queue order (#1, #2, ...)
  const activeBlock = useMemo(
    () => placed.find((p) => p.block.status === "active")?.block
      ?? placed.find((p) => nowHour >= p.startHour && nowHour <= p.endHour && p.block.status !== "done")?.block
      ?? null,
    [placed, nowHour],
  );

  const queue = useMemo(() => {
    const upcoming = placed
      .filter((p) => p.block.id !== activeBlock?.id && p.block.status !== "done" && p.endHour > nowHour)
      .sort((a, b) => a.startHour - b.startHour)
      .map((p) => p.block);
    const indexById: Record<number, number> = {};
    upcoming.forEach((b, i) => { indexById[b.id] = i + 1; });
    return { upcoming, indexById };
  }, [placed, activeBlock, nowHour]);

  // Auto-scroll smoothly to active task or `now`
  const scrollToTarget = useCallback((smooth = true) => {
    const el = scrollRef.current;
    if (!el) return;
    const focusHour = activeBlock
      ? Math.max(cfg.minH, toLocalHour(activeBlock.start_at, dayStartMs) - 0.5)
      : Math.max(cfg.minH, nowHour - 1.2);
    const targetX = xOf(focusHour) - el.clientWidth * 0.18;
    el.scrollTo({ left: Math.max(0, targetX), behavior: smooth ? "smooth" : "auto" });
  }, [activeBlock, cfg.minH, dayStartMs, nowHour, xOf]);

  useEffect(() => {
    const id = requestAnimationFrame(() => scrollToTarget(false));
    return () => { cancelAnimationFrame(id); };
  }, [scale, activeBlock?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const selectedBlock = useMemo(
    () => blocks.find((b) => b.id === selectedId) ?? null,
    [blocks, selectedId],
  );
  const selectedTask = selectedBlock?.task_id ? tasks[selectedBlock.task_id] : undefined;

  const ticks = useMemo(() => {
    const out: number[] = [];
    for (let h = cfg.minH; h <= cfg.maxH; h++) out.push(h);
    return out;
  }, [cfg.minH, cfg.maxH]);

  const handleMouseMove = (e: React.MouseEvent<HTMLDivElement>) => {
    if (!scrollRef.current) return;
    const rect = scrollRef.current.getBoundingClientRect();
    const x = e.clientX - rect.left + scrollRef.current.scrollLeft;
    const h = cfg.minH + (x / totalWidth) * span;
    setHoverHour(Math.max(cfg.minH, Math.min(cfg.maxH, h)));
  };

  const trackHeight = Math.max(126, maxLanes * 78 + 20);
  const nowX = xOf(nowHour);
  const nowVisible = nowHour >= cfg.minH && nowHour <= cfg.maxH;

  return (
    <section className="tile flex h-full flex-col overflow-hidden p-0">
      {/* Header + Controls */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-4 py-3">
        <div className="flex items-center gap-2.5">
          <span className="grid h-7 w-7 place-items-center rounded-lg border border-line bg-surface-2 text-accent">
            <ListOrdered size={14} />
          </span>
          <div>
            <h2 className="text-sm font-semibold tracking-tight text-ink">Execution timeline</h2>
            <p className="text-[11px] text-muted">
              {hoverHour != null
                ? <span>Cursor at <b className="font-mono text-ink">{fmtHour(hoverHour)}</b></span>
                : <span>Auto-centered on what's running & queued next</span>}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <button
            onClick={() => scrollToTarget(true)}
            className="flex items-center gap-1 rounded-lg border border-line bg-wash px-2.5 py-1 text-[11px] font-medium text-ink/85 transition hover:border-accent/40 hover:text-accent"
            title="Scroll back to active task / now"
          >
            <Crosshair size={11} /> Focus active
          </button>

          <div className="flex items-center rounded-xl border border-line bg-wash p-0.5 text-[11px]">
            {(Object.keys(SCALE_CFG) as ScaleMode[]).map((k) => (
              <button
                key={k}
                onClick={() => setScale(k)}
                className={cn(
                  "rounded-lg px-2.5 py-1 font-medium transition",
                  scale === k ? "bg-surface-2 text-ink shadow-xs" : "text-muted hover:text-ink",
                )}
              >
                {SCALE_CFG[k].label}
              </button>
            ))}
          </div>

          <button
            onClick={() => setShowStats((v) => !v)}
            className={cn(
              "flex items-center gap-1 rounded-xl border px-2.5 py-1 text-[11px] font-medium transition",
              showStats ? "border-accent/40 bg-accent/10 text-accent" : "border-line bg-wash text-muted hover:text-ink",
            )}
            title="Day analytics: totals, life areas, status, and plan vs. actual dots per 10 minutes"
          >
            <BarChart3 size={12} /> Stats
          </button>

          {activity?.available && (
            <button
              onClick={() => setShowActual((s) => !s)}
              className={cn(
                "flex items-center gap-1 rounded-xl border px-2.5 py-1 text-[11px] font-medium transition",
                showActual
                  ? "border-s-progress/50 bg-s-progress/10 text-s-progress"
                  : "border-line bg-wash text-muted hover:text-ink",
              )}
              title="Overlay ActivityWatch actual PC activity"
            >
              <Activity size={12} /> Actual
            </button>
          )}
        </div>
      </div>

      {/* Always-visible Active + Queue Banner */}
      <div className="flex flex-wrap items-center gap-2 border-b border-line/70 bg-surface-2/60 px-4 py-2 text-xs">
        {activeBlock ? (
          <button
            onClick={() => setSelectedId(activeBlock.id)}
            className="flex items-center gap-2 rounded-lg border border-s-progress/40 bg-s-progress/10 px-2.5 py-1 text-left transition hover:brightness-110"
          >
            <span className="h-2 w-2 rounded-full bg-s-progress animate-pulse" />
            <span className="font-mono text-[10px] font-bold uppercase tracking-wider text-s-progress">Now</span>
            <span className="max-w-[190px] truncate font-semibold text-ink">{activeBlock.title}</span>
            <span className="font-mono text-[10px] text-muted">{hm(activeBlock.start_at)}–{hm(activeBlock.end_at)}</span>
          </button>
        ) : (
          <span className="flex items-center gap-1.5 rounded-lg border border-line bg-paper/60 px-2.5 py-1 text-[11px] text-muted">
            <Clock size={11} /> Nothing running right now
          </span>
        )}

        {queue.upcoming.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-[10px] font-semibold uppercase tracking-wider text-muted">Queue:</span>
            {queue.upcoming.slice(0, 3).map((b, i) => (
              <button
                key={b.id}
                onClick={() => setSelectedId(b.id)}
                className="flex items-center gap-1.5 rounded-lg border border-line bg-paper/75 px-2 py-1 text-[11px] transition hover:border-accent/40"
              >
                <span className="font-mono text-[10px] font-bold text-s-planned">#{i + 1}</span>
                <span className="h-1.5 w-1.5 rounded-full" style={{ background: areaColor(b.area) }} />
                <span className="max-w-[140px] truncate font-medium text-ink">{b.title}</span>
                <span className="font-mono text-[10px] text-muted">{hm(b.start_at)}</span>
              </button>
            ))}
          </div>
        )}
      </div>

      {showStats && <DayStatsPanel stats={stats} hasActivity={!!activity?.available} />}

      {/* Horizontally Scrollable Timeline Grid */}
      <div
        ref={scrollRef}
        onMouseMove={handleMouseMove}
        onMouseLeave={() => setHoverHour(null)}
        className="relative flex-1 overflow-x-auto select-none"
      >
        <div style={{ width: totalWidth }} className="relative">
          {/* Hour Axis */}
          <div className="relative h-7 border-b border-line/70 bg-surface-2/40">
            {ticks.map((h) => (
              <div
                key={h}
                className="absolute top-0 flex h-full items-center border-l border-line/50 pl-1.5 font-mono text-[10px] tabular-nums text-muted"
                style={{ left: xOf(h) }}
              >
                {hourLabel(h)}
              </div>
            ))}
          </div>

          {/* Dot lanes: one dot per 10 minutes (plan by status; actual PC use when ActivityWatch is on) */}
          {showStats && (
            <div className="relative border-b border-line/70 bg-paper/40" style={{ height: activity?.available ? 30 : 18 }}>
              <span className="pointer-events-none sticky left-2 z-10 inline-block font-mono text-[8.5px] uppercase tracking-wider text-muted" style={{ top: 4 }}>
                Plan
              </span>
              {stats.slots.map((sl, i) => {
                if (sl.hour < cfg.minH || sl.hour >= cfg.maxH) return null;
                const d = Math.max(4, Math.min(8, (cfg.pxPerHr / 6) * 0.55));
                const x = xOf(sl.hour + 1 / 12);
                return (
                  <span key={i}>
                    <span
                      title={`${fmtHour(sl.hour)} · ${sl.planLabel}`}
                      className={cn("tb-dot absolute block", sl.plan && "on")}
                      style={{ left: x - d / 2, top: 9 - d / 2, width: d, height: d, background: sl.plan ?? undefined, animationDelay: `${(i % 72) * 12}ms` }}
                    />
                    {activity?.available && (
                      <span
                        title={`${fmtHour(sl.hour)} · ${sl.actualLabel}`}
                        className={cn("tb-dot absolute block", sl.actual && "on")}
                        style={{ left: x - d / 2, top: 21 - d / 2, width: d, height: d, background: sl.actual ?? undefined, animationDelay: `${(i % 72) * 12}ms` }}
                      />
                    )}
                  </span>
                );
              })}
            </div>
          )}

          {/* Main Schedule Track */}
          <div className="telemetry-grid relative bg-wash/60" style={{ height: trackHeight }}>
            {/* Vertical gridlines (hourly + subtle 30m tick) */}
            {ticks.map((h) => (
              <div key={h}>
                <div className="pointer-events-none absolute inset-y-0 border-l border-line/60" style={{ left: xOf(h) }} />
                {h < cfg.maxH && (
                  <div
                    className="pointer-events-none absolute inset-y-0 border-l border-dashed border-line/25"
                    style={{ left: xOf(h + 0.5) }}
                  />
                )}
              </div>
            ))}

            {/* Elapsed veil */}
            {nowVisible && (
              <div
                className="pointer-events-none absolute inset-y-0 left-0 bg-wash/45"
                style={{ width: Math.max(0, nowX) }}
              />
            )}

            {/* Routine anchors */}
            {routines.map((b) => {
              const s = toLocalHour(b.start_at, dayStartMs);
              const e = toLocalHour(b.end_at, dayStartMs);
              if (e <= cfg.minH || s >= cfg.maxH) return null;
              const left = xOf(Math.max(cfg.minH, s));
              const width = Math.max(24, xOf(Math.min(cfg.maxH, e)) - left);
              return (
                <div
                  key={b.id}
                  title={`${b.title} · ${hm(b.start_at)}–${hm(b.end_at)} (Routine)`}
                  className="pointer-events-none absolute inset-y-1.5 flex items-end rounded-xl border border-dashed border-line/70 bg-routine/35 px-2.5 pb-1.5 text-[10px] text-muted"
                  style={{ left, width }}
                >
                  <span className="truncate">{b.title}</span>
                </div>
              );
            })}

            {/* Clickable Free Gaps */}
            {freeGaps.map((g, idx) => {
              const left = xOf(g.startHour);
              const width = xOf(g.endHour) - left;
              if (width < 46) return null;
              return (
                <button
                  key={`gap-${idx}`}
                  onClick={() => onFillGap(`Schedule something for ${fmtHour(g.startHour)}–${fmtHour(g.endHour)} (${g.minutes}m free)`)}
                  title={`${g.minutes}m free (${fmtHour(g.startHour)}–${fmtHour(g.endHour)}) · Click to schedule`}
                  className="group absolute bottom-2.5 top-2.5 flex items-center justify-center rounded-xl border border-dashed border-line/80 bg-paper/20 text-[11px] text-muted/80 transition hover:border-accent/50 hover:bg-accent-soft/30 hover:text-accent"
                  style={{ left: left + 3, width: width - 6 }}
                >
                  <span className="flex items-center gap-1 rounded-full px-2 py-0.5 transition group-hover:bg-paper/85">
                    <Plus size={11} />
                    {mins(g.minutes)} free
                  </span>
                </button>
              );
            })}

            {/* Scheduled Task / Goal Blocks */}
            {placed.map(({ block: b, startHour, endHour, lane, lanes }) => {
              if (endHour <= cfg.minH || startHour >= cfg.maxH) return null;
              const left = xOf(Math.max(cfg.minH, startHour));
              const right = xOf(Math.min(cfg.maxH, endHour));
              const width = Math.max(48, right - left);
              const st = blockStatus(b, now);
              const stColor = STATUS[st].color;
              const area = areaOf(b.area);
              const t = b.task_id ? tasks[b.task_id] : undefined;
              const steps = t?.checklist ?? [];
              const doneSteps = steps.filter((s) => s.done).length;
              const isSelected = selectedId === b.id;
              const isRunning = activeBlock?.id === b.id;
              const qPos = queue.indexById[b.id];
              const laneH = (trackHeight - 16) / lanes;
              const topPx = 8 + lane * laneH;
              const durMin = Math.round((endHour - startHour) * 60);

              return (
                <button
                  key={b.id}
                  onClick={() => setSelectedId((cur) => (cur === b.id ? null : b.id))}
                  title={`${b.title}\n${hm(b.start_at)}–${hm(b.end_at)} · ${STATUS[st].label}`}
                  className={cn(
                    "group absolute flex flex-col overflow-hidden rounded-xl border px-3 py-2 text-left transition-all",
                    st === "progress" && "glow-progress",
                    st === "missed" && "glow-missed",
                    st === "paused" && "glow-paused",
                    st === "done" && "opacity-60",
                    isSelected && "ring-2 ring-accent",
                  )}
                  style={{
                    top: topPx,
                    height: Math.max(52, laneH - 4),
                    left: left + 3,
                    width: width - 6,
                    background: tint(st, isRunning ? 22 : 14),
                    borderColor: `color-mix(in srgb, ${stColor} ${isSelected || isRunning ? 75 : 42}%, var(--color-line))`,
                  }}
                >
                  {/* Top status & queue row */}
                  <div className="flex items-center gap-1.5 text-[10px] font-semibold leading-none">
                    <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: areaColor(area) }} />
                    <span className="uppercase tracking-wider" style={{ color: stColor }}>
                      {isRunning ? "Running" : qPos ? `Queue #${qPos}` : STATUS[st].label}
                    </span>
                    <span className="ml-auto font-mono tabular-nums text-muted">{mins(durMin)}</span>
                  </div>

                  {/* Title */}
                  <span className="mt-1 truncate text-xs font-semibold text-ink">{b.title}</span>

                  {/* Footer: time + subtask progress */}
                  <div className="mt-auto flex items-center gap-2 pt-1">
                    <span className="font-mono text-[10px] tabular-nums text-muted">
                      {hm(b.start_at)}–{hm(b.end_at)}
                    </span>
                    {steps.length > 0 && (
                      <div className="flex flex-1 items-center gap-1.5">
                        <div className="h-1 flex-1 overflow-hidden rounded-full bg-black/25">
                          <div
                            className="h-full rounded-full"
                            style={{ width: `${(doneSteps / steps.length) * 100}%`, background: stColor }}
                          />
                        </div>
                        <span className="font-mono text-[9.5px] tabular-nums text-muted">
                          {doneSteps}/{steps.length}
                        </span>
                      </div>
                    )}
                  </div>
                </button>
              );
            })}

            {/* Hover Scrubber */}
            {hoverHour != null && (
              <div
                className="pointer-events-none absolute inset-y-0 z-10 border-l border-dashed border-ink/35"
                style={{ left: xOf(hoverHour) }}
              />
            )}

            {/* Live Now Beam */}
            {nowVisible && (
              <div
                className="pointer-events-none absolute inset-y-0 z-20 flex flex-col items-center"
                style={{ left: nowX, transform: "translateX(-50%)" }}
              >
                <span className="rounded-b-md bg-accent px-1.5 py-0.5 font-mono text-[9.5px] font-bold tabular-nums text-on-accent shadow-sm">
                  {fmtHour(nowHour)}
                </span>
                <div
                  className="w-[1.5px] flex-1 bg-accent/80"
                  style={{ boxShadow: "0 0 10px var(--color-accent)" }}
                />
              </div>
            )}
          </div>

          {/* Optional ActivityWatch Actual PC Activity Track */}
          {showActual && activity?.available && (
            <div className="relative h-8 border-t border-line bg-surface-2/50">
              <span className="pointer-events-none sticky left-2 top-1.5 z-10 inline-block rounded bg-paper/90 px-1.5 py-0.5 text-[9px] font-semibold uppercase tracking-wider text-muted">
                Actual PC
              </span>
              {activity.events.map((e, i) => {
                const s = toLocalHour(e.start_at, dayStartMs);
                const en = toLocalHour(e.end_at, dayStartMs);
                if (en <= cfg.minH || s >= cfg.maxH) return null;
                const left = xOf(Math.max(cfg.minH, s));
                const width = Math.max(4, xOf(Math.min(cfg.maxH, en)) - left);
                return (
                  <div
                    key={i}
                    title={`${e.app}: ${e.title} (${hm(e.start_at)}–${hm(e.end_at)})`}
                    className="absolute bottom-1.5 top-1.5 overflow-hidden rounded bg-s-progress/75 px-1 text-[9px] font-medium text-black"
                    style={{ left, width }}
                  >
                    {width > 36 && <span className="truncate">{e.app}</span>}
                  </div>
                );
              })}
              {activity.afk.map((e, i) => {
                const s = toLocalHour(e.start_at, dayStartMs);
                const en = toLocalHour(e.end_at, dayStartMs);
                if (en <= cfg.minH || s >= cfg.maxH) return null;
                const left = xOf(Math.max(cfg.minH, s));
                const width = Math.max(4, xOf(Math.min(cfg.maxH, en)) - left);
                return (
                  <div
                    key={`afk-${i}`}
                    title={`Away (${hm(e.start_at)}–${hm(e.end_at)})`}
                    className="absolute bottom-2 top-2 rounded bg-afk/75"
                    style={{ left, width }}
                  />
                );
              })}
            </div>
          )}
        </div>
      </div>

      {/* Inline Block Quick-Inspector when a block is clicked */}
      {selectedBlock && (
        <div className="flex flex-wrap items-center gap-3 border-t border-line bg-surface-2/85 px-4 py-2.5 text-xs">
          <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: areaColor(selectedBlock.area) }} />
          <div className="min-w-0 flex-1">
            <p className="truncate font-semibold text-ink">{selectedBlock.title}</p>
            <p className="truncate text-[11px] text-muted">
              {hm(selectedBlock.start_at)}–{hm(selectedBlock.end_at)} · {AREA_LABEL[areaOf(selectedBlock.area)]}
              {selectedTask?.why ? ` · ${selectedTask.why}` : selectedBlock.why ? ` · ${selectedBlock.why}` : ""}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            {selectedBlock.status === "planned" && (
              <button
                onClick={() => api(`/blocks/${selectedBlock.id}/start`, { method: "POST" }).then(onChanged)}
                className="flex items-center gap-1 rounded-lg px-2.5 py-1 font-semibold text-black"
                style={{ background: "var(--color-s-progress)" }}
              >
                <Play size={11} /> Start
              </button>
            )}
            {selectedBlock.status === "active" && selectedBlock.task_id && (
              <button
                onClick={() => onFocus()}
                className="flex items-center gap-1 rounded-lg bg-accent/15 px-2.5 py-1 font-medium text-accent hover:bg-accent hover:text-on-accent"
              >
                <Maximize2 size={11} /> Focus
              </button>
            )}
            {selectedBlock.status === "active" && selectedBlock.task_id && (
              <button
                onClick={() => onPauseBlock(selectedBlock)}
                className="flex items-center gap-1 rounded-lg border border-line bg-paper px-2.5 py-1 text-ink hover:border-s-paused/50"
              >
                <Pause size={11} /> Pause
              </button>
            )}
            {selectedBlock.status !== "done" && (
              <button
                onClick={() => onCompleteBlock(selectedBlock)}
                className="flex items-center gap-1 rounded-lg border border-line bg-paper px-2.5 py-1 text-ink hover:border-s-done/50"
              >
                <CheckCircle2 size={11} /> Done
              </button>
            )}
            {selectedBlock.task_id && (
              <button
                onClick={() => openTaskPage(selectedBlock.task_id!)}
                className="flex items-center gap-1 rounded-lg border border-line bg-paper px-2.5 py-1 font-medium text-ink hover:border-accent/40"
              >
                Open task <ArrowUpRight size={12} />
              </button>
            )}
            {!selectedBlock.task_id && selectedBlock.goal_slug && (
              <button
                onClick={() => openGoalPage(selectedBlock.goal_slug!)}
                className="flex items-center gap-1 rounded-lg border border-line bg-paper px-2.5 py-1 font-medium text-ink hover:border-accent/40"
              >
                Open goal <ArrowUpRight size={12} />
              </button>
            )}
            <button
              onClick={() => setSelectedId(null)}
              aria-label="Close inspector"
              className="rounded-lg p-1 text-muted hover:bg-hover hover:text-ink"
            >
              <X size={13} />
            </button>
          </div>
        </div>
      )}

      {placed.length === 0 && (
        <div className="flex items-center justify-between border-t border-line/70 px-4 py-2 text-xs text-muted">
          <span className="flex items-center gap-1.5">
            <Clock size={12} /> No work blocks scheduled yet today.
          </span>
          <button
            onClick={() => onFillGap("Plan my day from right now with breaks")}
            className="flex items-center gap-1 text-accent hover:underline"
          >
            <Sparkles size={12} /> Plan with Tempus →
          </button>
        </div>
      )}
    </section>
  );
}

// ---------------------------------------------------------------- day analytics

interface Slot { hour: number; plan: string | null; planLabel: string; actual: string | null; actualLabel: string }
interface DayStats {
  plannedMin: number; doneMin: number; leftMin: number; missedMin: number; freeMin: number;
  onPlanPct: number | null; pcMin: number; afkMin: number; switches: number;
  byStatus: Record<Status, number>; byArea: { area: string; min: number }[]; slots: Slot[];
}

const overlapMin = (a1: number, a2: number, b1: number, b2: number) => Math.max(0, Math.min(a2, b2) - Math.max(a1, b1)) * 60;

function dayStats(
  placed: PlacedBlock[], routines: Block[], activity: ActivityDay | null, now: Date, dayStartMs: number, gaps: FreeGap[],
): DayStats {
  const nowH = (now.getTime() - dayStartMs) / 3_600_000;
  const byStatus: Record<Status, number> = { progress: 0, planned: 0, done: 0, missed: 0, paused: 0 };
  const areaMin: Record<string, number> = {};
  let plannedMin = 0, leftMin = 0;
  for (const p of placed) {
    const m = (p.endHour - p.startHour) * 60;
    const st = blockStatus(p.block, now);
    plannedMin += m;
    byStatus[st] += m;
    if (st !== "done" && st !== "missed") leftMin += Math.max(0, (p.endHour - Math.max(nowH, p.startHour)) * 60);
    const a = areaOf(p.block.area);
    areaMin[a] = (areaMin[a] ?? 0) + m;
  }

  const ev = (activity?.available ? activity.events : []).map((e) => [toLocalHour(e.start_at, dayStartMs), toLocalHour(e.end_at, dayStartMs), e.app] as const);
  const afk = (activity?.available ? activity.afk : []).map((e) => [toLocalHour(e.start_at, dayStartMs), toLocalHour(e.end_at, dayStartMs)] as const);
  let pcMin = 0, afkMin = 0, switches = 0, elapsedPlan = 0, onPlan = 0;
  ev.forEach(([s, e], i) => { pcMin += (e - s) * 60; if (i > 0 && ev[i - 1][2] !== ev[i][2]) switches += 1; });
  afk.forEach(([s, e]) => { afkMin += (e - s) * 60; });
  for (const p of placed) {
    const end = Math.min(nowH, p.endHour);
    if (end <= p.startHour) continue;
    elapsedPlan += (end - p.startHour) * 60;
    ev.forEach(([s, e]) => { onPlan += overlapMin(p.startHour, end, s, e); });
  }

  const slots: Slot[] = [];
  for (let i = 0; i < 144; i++) {
    const h = i / 6, mid = h + 1 / 12;
    const blk = placed.find((p) => mid >= p.startHour && mid < p.endHour);
    const rt = !blk && routines.find((b) => mid >= toLocalHour(b.start_at, dayStartMs) && mid < toLocalHour(b.end_at, dayStartMs));
    const st = blk ? blockStatus(blk.block, now) : null;
    const active = ev.reduce((a, [s, e]) => a + overlapMin(h, h + 1 / 6, s, e), 0);
    const away = afk.reduce((a, [s, e]) => a + overlapMin(h, h + 1 / 6, s, e), 0);
    slots.push({
      hour: h,
      plan: st ? STATUS[st].color : rt ? "color-mix(in srgb, var(--color-muted) 45%, transparent)" : null,
      planLabel: blk ? `${blk.block.title} (${STATUS[st!].label})` : rt ? `${rt.title} (routine)` : "free",
      actual: h > nowH ? null : active >= 4 ? "var(--color-accent)" : away >= 4 ? "color-mix(in srgb, var(--color-muted) 30%, transparent)" : null,
      actualLabel: h > nowH ? "later" : active >= 4 ? `on the PC ${Math.round(active)}m` : away >= 4 ? "away" : "no data",
    });
  }

  return {
    plannedMin: Math.round(plannedMin), doneMin: Math.round(byStatus.done), leftMin: Math.round(leftMin),
    missedMin: Math.round(byStatus.missed), freeMin: gaps.reduce((a, g) => a + g.minutes, 0),
    onPlanPct: activity?.available && elapsedPlan > 0 ? Math.min(100, Math.round((onPlan / elapsedPlan) * 100)) : null,
    pcMin: Math.round(pcMin), afkMin: Math.round(afkMin), switches,
    byStatus, byArea: Object.entries(areaMin).map(([area, min]) => ({ area, min })).sort((a, b) => b.min - a.min), slots,
  };
}

const fmtMin = (v: number) => mins(Math.round(v));

function DayStatsPanel({ stats, hasActivity }: { stats: DayStats; hasActivity: boolean }) {
  const statusOrder: Status[] = ["done", "progress", "planned", "paused", "missed"];
  return (
    <div className="grid gap-4 border-b border-line/70 px-4 py-3.5 lg:grid-cols-12">
      <div className="grid grid-cols-3 gap-x-4 gap-y-3 sm:grid-cols-6 lg:col-span-7">
        <Figure value={stats.plannedMin} format={fmtMin} label="Planned" />
        <Figure value={stats.doneMin} format={fmtMin} label="Done" color="var(--color-s-done)" />
        <Figure value={stats.leftMin} format={fmtMin} label="Left" color="var(--color-s-planned)" />
        <Figure value={stats.freeMin} format={fmtMin} label="Free" />
        <Figure value={stats.missedMin} format={fmtMin} label="Missed" color={stats.missedMin ? "var(--color-s-missed)" : undefined} />
        {hasActivity && stats.onPlanPct !== null
          ? <Figure value={stats.onPlanPct} format={(v) => `${Math.round(v)}%`} label="On plan" color="var(--color-accent)"
              sub={`${mins(stats.pcMin)} PC · ${stats.switches} switches`} />
          : <Figure value={stats.plannedMin ? (stats.doneMin / stats.plannedMin) * 100 : 0} format={(v) => `${Math.round(v)}%`} label="Complete" color="var(--color-accent)" />}
      </div>
      <div className="space-y-2.5 lg:col-span-5">
        <div>
          <p className="tb-label mb-1.5">Life areas</p>
          <DotShare segs={stats.byArea.map((a) => ({ value: a.min, color: areaColor(a.area), label: `${AREA_LABEL[areaOf(a.area)]} ${mins(Math.round(a.min))}` }))} />
          <div className="mt-1.5 flex flex-wrap gap-x-3 gap-y-0.5 font-mono text-[9.5px] text-muted">
            {stats.byArea.slice(0, 5).map((a) => (
              <span key={a.area} className="flex items-center gap-1">
                <span className="h-1.5 w-1.5 rounded-full" style={{ background: areaColor(a.area) }} />
                {AREA_LABEL[areaOf(a.area)]} {mins(Math.round(a.min))}
              </span>
            ))}
            {!stats.byArea.length && <span>nothing planned yet</span>}
          </div>
        </div>
        <div>
          <p className="tb-label mb-1.5">Status</p>
          <DotShare count={48} segs={statusOrder.map((k) => ({ value: stats.byStatus[k], color: STATUS[k].color, label: `${STATUS[k].label} ${mins(Math.round(stats.byStatus[k]))}` }))} />
        </div>
      </div>
    </div>
  );
}
