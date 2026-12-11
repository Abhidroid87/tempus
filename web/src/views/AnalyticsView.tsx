import { useEffect, useState } from "react";
import type { DailyAnalytics } from "../api";
import { api, mins } from "../api";
import { AppBars } from "../components/AppBars";
import { Card, Choice, cn } from "../components/ui";

// ActivityWatch-style analytics (period usage bars + top apps), plus what only Tempus knows:
// planned vs done, when you pause (and why), and when your sessions go smoothly.
interface Patterns {
  pause_heatmap: Record<string, number[][]>;
  energy_by_hour: { hour: number; sessions: number; smooth_share: number; overrun: number }[];
  window_days: number;
}
const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const REASONS = [{ value: "all", label: "All" }, { value: "sleepy", label: "Sleepy" }, { value: "lost_focus", label: "Lost focus" },
  { value: "urgent_work", label: "Urgent work" }, { value: "blocked", label: "Blocked" }];

export function AnalyticsView({ version }: { version: number }) {
  const [span, setSpan] = useState("7");
  const [d, setD] = useState<DailyAnalytics | null>(null);
  const [p, setP] = useState<Patterns | null>(null);
  const [reason, setReason] = useState("all");
  useEffect(() => { api<DailyAnalytics>(`/analytics/daily?days=${span}`).then(setD); }, [span, version]);
  useEffect(() => { api<Patterns>("/analytics/patterns?days=90").then(setP); }, [version]);
  const top = Math.max(1, ...(d?.days.map((x) => Math.max(x.planned_min, x.pc_active_min, x.done_min)) ?? [1]));
  const heat = p?.pause_heatmap[reason] ?? DAYS.map(() => Array(12).fill(0));
  const hot = Math.max(1, ...heat.flat());
  const totals = d?.days.reduce((a, x) => ({ planned: a.planned + x.planned_min, done: a.done + x.done_min, pc: a.pc + x.pc_active_min, dis: a.dis + x.distracted_min }), { planned: 0, done: 0, pc: 0, dis: 0 });

  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-2xl">Analytics</h2>
          {totals && <p className="text-sm text-muted"><b>Planned</b> {mins(totals.planned)} · <b>Done</b> {mins(totals.done)} · <b>PC active</b> {d?.activitywatch ? mins(totals.pc) : "ActivityWatch off"} · <b>Distracted</b> {mins(totals.dis)}</p>}
        </div>
        <Choice value={span} onChange={setSpan} options={[{ value: "7", label: "7 days" }, { value: "14", label: "14 days" }, { value: "30", label: "30 days" }]} />
      </header>

      <Card>
        <h3 className="mb-3 text-sm">Planned · done · at the PC · distracted</h3>
        <div className="flex h-48 items-end gap-2">
          {d?.days.map((x) => (
            <div key={x.date} className="flex h-full flex-1 flex-col justify-end" title={`${x.date}\nplanned ${mins(x.planned_min)} · done ${mins(x.done_min)} · PC ${mins(x.pc_active_min)} · distracted ${mins(x.distracted_min)}`}>
              <div className="flex items-end gap-[2px]">
                {[["bg-accent/30", x.planned_min], ["bg-accent", x.done_min], ["bg-s-progress", x.pc_active_min], ["bg-s-missed/80", x.distracted_min]].map(([c, v], i) => (
                  <div key={i} className={cn("flex-1 rounded-t-sm", c as string)} style={{ height: `${((v as number) / top) * 160}px` }} />
                ))}
              </div>
              <span className="mt-1 text-center text-[10px] text-muted">{new Date(`${x.date}T12:00`).toLocaleDateString([], span === "7" ? { weekday: "short" } : { day: "numeric" })}</span>
            </div>
          ))}
        </div>
        <p className="mt-2 flex flex-wrap gap-3 text-[11px] text-muted">
          <span><i className="mr-1 inline-block h-2 w-2 rounded-sm bg-accent/30" />Planned</span><span><i className="mr-1 inline-block h-2 w-2 rounded-sm bg-accent" />Done</span>
          <span><i className="mr-1 inline-block h-2 w-2 rounded-sm bg-s-progress" />PC active (not AFK)</span><span><i className="mr-1 inline-block h-2 w-2 rounded-sm bg-s-missed/80" />Distracting apps</span>
        </p>
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <h3 className="mb-2 text-sm">Top applications</h3>
          <AppBars items={(d?.top_apps ?? []).map((a) => ({ name: a.app, minutes: a.minutes }))} empty="Start ActivityWatch to see real PC activity" />
        </Card>
        <Card>
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm">When you pause <span className="text-muted">· last {p?.window_days ?? 90} days</span></h3>
            <Choice value={reason} onChange={setReason} options={REASONS} />
          </div>
          <div className="grid grid-cols-[2.5rem_repeat(12,1fr)] gap-[3px] text-[10px] text-muted">
            <span />{Array.from({ length: 12 }, (_, i) => <span key={i} className="text-center">{String(i * 2).padStart(2, "0")}</span>)}
            {heat.map((row, di) => [
              <span key={`l${di}`} className="self-center">{DAYS[di]}</span>,
              ...row.map((n, hi) => <div key={`${di}-${hi}`} title={`${DAYS[di]} ${hi * 2}:00–${hi * 2 + 2}:00 · ${n} pause(s)`}
                className="aspect-square rounded-[3px]" style={{ background: n ? `color-mix(in srgb, var(--color-s-missed) ${Math.round(20 + 80 * (n / hot))}%, transparent)` : "var(--color-hover)" }} />),
            ])}
          </div>
        </Card>
      </div>

      <Card>
        <h3 className="mb-1 text-sm">Energy by hour <span className="text-muted">· share of sessions you rated easy/balanced</span></h3>
        {!p?.energy_by_hour.length ? <p className="py-6 text-center text-sm text-muted">Complete a few sessions with a difficulty rating to see your sharp hours.</p> : (
          <div className="flex h-36 items-end gap-1">
            {Array.from({ length: 24 }, (_, h) => p.energy_by_hour.find((e) => e.hour === h)).map((e, h) => (
              <div key={h} className="flex h-full flex-1 flex-col justify-end" title={e ? `${h}:00 · ${e.sessions} sessions · ${Math.round(e.smooth_share * 100)}% smooth · ran ${e.overrun}× planned` : `${h}:00 · no sessions`}>
                <div className="rounded-t-sm" style={{ height: `${(e?.smooth_share ?? 0) * 110}px`, background: e ? `color-mix(in srgb, var(--color-s-progress) ${Math.round(35 + 65 * Math.min(1, e.sessions / 5))}%, transparent)` : "transparent" }} />
                <span className="mt-1 text-center text-[9px] text-muted">{h % 3 === 0 ? h : ""}</span>
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}
