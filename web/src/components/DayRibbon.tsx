import { useEffect, useRef } from "react";
import * as vis from "vis-timeline/standalone";
import type { ActivityDay, Block, Ghost } from "../api";
import { hm } from "../api";

// Planned (solver) vs Actual (ActivityWatch) for one day, plus an optional Ghost lane that
// previews what locking a draft would do. vis-timeline does all rendering, zoom and drag.
interface Props {
  blocks: Block[];
  tiers: Record<number, number>;
  activity: ActivityDay | null;
  ghost: Ghost[] | null;
  onSelectTask?: (taskId: number) => void;
  day?: string;   // YYYY-MM-DD shown (default today)
  days?: number;  // >1 = multi-day timeblock view
}

function windowFor(day: string | undefined, days: number): [Date, Date] {
  const start = day ? new Date(`${day}T00:00:00`) : new Date();
  start.setHours(days > 1 ? 0 : 6, 0, 0, 0);
  const end = new Date(start);
  if (days > 1) end.setDate(end.getDate() + days); else end.setHours(24, 0, 0, 0);
  return [start, end];
}

// Scroll to where a draft would land (it may be tomorrow), keeping a little context around it.
function focusOn(tl: { setWindow(a: Date, b: Date, o?: object): void }, iso: string) {
  const t = new Date(iso).getTime();
  tl.setWindow(new Date(t - 3 * 3600e3), new Date(t + 5 * 3600e3), { animation: false });
}

// The standalone bundle exports DataSet at runtime but its typings omit it; it must come from the
// same bundle as Timeline (a separately bundled vis-data DataSet is not recognised).
type Rows = Record<string, unknown>;
interface DataSetLike { clear(): void; add(rows: Rows[]): void }
const DataSet = (vis as unknown as { DataSet: new () => DataSetLike }).DataSet;
const { Timeline } = vis;

const esc = (s: string) => s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]!);

export function DayRibbon({ blocks, tiers, activity, ghost, onSelectTask, day, days = 1 }: Props) {
  const host = useRef<HTMLDivElement>(null);
  const tl = useRef<InstanceType<typeof Timeline> | null>(null);
  const items = useRef<DataSetLike>(new DataSet());
  const groups = useRef<DataSetLike>(new DataSet());
  const select = useRef(onSelectTask);
  select.current = onSelectTask;

  useEffect(() => {
    if (!host.current) return;
    const [start, end] = windowFor(day, days);
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    tl.current = new Timeline(host.current, items.current as any, groups.current as any, {
      start, end, stack: false, zoomMin: 60 * 60 * 1000, zoomMax: 10 * 24 * 60 * 60 * 1000,
      margin: { item: { horizontal: 1, vertical: 6 } }, orientation: "top", selectable: true,
      showCurrentTime: true, groupHeightMode: "fixed", maxHeight: 260,
      tooltip: { followMouse: true, overflowMethod: "cap" },
      format: { minorLabels: { hour: "HH:mm", minute: "HH:mm" } },
    });
    tl.current.on("select", ({ items: sel }: { items: string[] }) => {
      const id = sel[0];
      if (id && id.startsWith("p-t")) select.current?.(Number(id.split("-")[2]));
    });
    return () => tl.current?.destroy();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const [start, end] = windowFor(day, days);
    tl.current?.setWindow(start, end, { animation: false });
  }, [day, days]);

  useEffect(() => {
    // activity === null means "preview mode": no Actual lane, just Now vs If locked.
    const g = [
      { id: "planned", content: activity === null ? "Now" : "Planned" },
      ...(activity !== null ? [{ id: "actual", content: "Actual" }] : []),
      ...(ghost ? [{ id: "ghost", content: "If locked" }] : []),
    ];
    groups.current.clear();
    groups.current.add(g);

    const data: Record<string, unknown>[] = [];
    for (const b of blocks) {
      const cls = b.kind === "routine" ? "routine" : b.kind === "goal" ? "goal" : `t${tiers[b.task_id ?? -1] ?? 2}`;
      data.push({
        id: b.task_id ? `p-t-${b.task_id}-${b.id}` : `p-a-${b.id}`, group: "planned", start: b.start_at, end: b.end_at,
        content: esc(b.title), className: `${cls} ${b.status}${b.kind !== "routine" && b.area ? ` area-${b.area}` : ""}`,
        title: `${esc(b.title)}<br>${hm(b.start_at)}–${hm(b.end_at)} · ${b.status}${b.why ? `<br><i>${esc(b.why)}</i>` : ""}`,
      });
    }
    if (activity?.available) {
      activity.events.forEach((e, i) => data.push({
        id: `a-${i}`, group: "actual", start: e.start_at, end: e.end_at, content: esc(e.app), className: "actual",
        title: `${esc(e.app)}<br>${esc(e.title)}<br>${hm(e.start_at)}–${hm(e.end_at)}`,
      }));
      activity.afk.forEach((e, i) => data.push({ id: `afk-${i}`, group: "actual", start: e.start_at, end: e.end_at, content: "away", className: "afk" }));
    }
    (ghost ?? []).forEach((g, i) => data.push({
      id: `g-${i}`, group: "ghost", start: g.start_at, end: g.end_at, content: esc(g.title),
      className: `ghost${g.draft ? " draft" : ""}`, title: `${g.draft ? "New: " : ""}${esc(g.title)}<br>${hm(g.start_at)}–${hm(g.end_at)}`,
    }));
    items.current.clear();
    items.current.add(data);
    const draft = ghost?.find((x) => x.draft);
    // Next frame: a freshly mounted timeline applies its initial window after this effect.
    if (draft) requestAnimationFrame(() => tl.current && focusOn(tl.current, draft.start_at));
  }, [blocks, tiers, activity, ghost]);

  return (
    <div>
      <div ref={host} />
      {activity && !activity.available && (
        <p className="mt-1 text-[11px] text-muted">Actual lane: {activity.reason}</p>
      )}
    </div>
  );
}
