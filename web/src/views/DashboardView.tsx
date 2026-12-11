import {
  ArrowUpRight, CalendarPlus, Check, CheckCircle2, Circle, Flame, FlaskConical,
  Lightbulb, Maximize2, MessageCircle, Moon, Pause, Play, SlidersHorizontal,
  Sparkles, Square, Star, Target, Timer, TrendingUp, Zap,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import type { ActivityDay, Block, Dashboard, Playbook, Task } from "../api";
import { api, hm, mins } from "../api";
import { CelestialClockDial } from "../components/CelestialClockDial";
import { CelestialTimeline } from "../components/CelestialTimeline";
import type { DayPlan } from "../components/YourDay";
import { DotColumns, SpaceBackdrop } from "../components/tb";
import { Button, Input, cn } from "../components/ui";
import { AREAS, AREA_LABEL, areaColor, areaOf } from "../lib/areas";
import { getCelestialState } from "../lib/celestial";
import { isoDay, openGoalPage, openTaskPage } from "../lib/router";
import { STATUS, blockStatus, tint } from "../lib/status";

interface Insights {
  stats: {
    focus_today_min: number;
    focus_yesterday_min: number;
    blocks_done: number;
    blocks_planned: number;
    streak_days: number;
    earned_today_min: number;
    week_focus_min: number;
    last_week_focus_min: number;
  };
  headline: string;
  points: { kind: string; text: string }[];
  ratings: { day: string; rating: number; helpful: string | null }[];
  last_review: { day: string; rating: number; reply?: string | null; changes: string[] } | null;
}

interface Daily {
  days: { date: string; planned_min: number; done_min: number }[];
}

const hrs = (m: number) => (m >= 60 ? `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, "0")}m` : `${m}m`);
const greeting = () => {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
};

export function DashboardView({
  dash, tasks, version, onChanged, onReview, onChat, onFill, onFocus, onPauseBlock, onCompleteBlock,
}: {
  dash: Dashboard;
  tasks: Record<number, Task>;
  version: number;
  onChanged: () => void;
  onReview: () => void;
  onChat: (prefill: string) => void;
  onPalette: () => void;
  onFill: () => void;
  onFocus: () => void;
  onPauseBlock: (b: Block) => void;
  onCompleteBlock: (b: Block) => void;
}) {
  const [ins, setIns] = useState<Insights | null>(null);
  const [daily, setDaily] = useState<Daily | null>(null);
  const [blocks, setBlocks] = useState<Block[]>([]);
  const [plan, setPlan] = useState<DayPlan | null>(null);
  const [activity, setActivity] = useState<ActivityDay | null>(null);
  const [playbook, setPlaybook] = useState<Playbook | null>(null);

  useEffect(() => {
    const todayIso = isoDay(new Date());
    api<Insights>("/insights").then(setIns).catch(() => undefined);
    api<Daily>("/analytics/daily?days=7").then(setDaily).catch(() => undefined);
    api<Block[]>("/schedule?include_routine=true").then(setBlocks).catch(() => undefined);
    api<DayPlan>("/day/plan").then(setPlan).catch(() => undefined);
    api<ActivityDay>(`/activity/day?day=${todayIso}`).then(setActivity).catch(() => undefined);
    api<Playbook>("/playbook").then(setPlaybook).catch(() => undefined);
  }, [version]);

  const st = ins?.stats;

  return (
    <div className="space-scope relative isolate space-y-5">
      <SpaceBackdrop />
      {/* Command Telemetry Header */}
      <CommandHeader
        plan={plan}
        st={st}
        blocks={blocks}
        currentBlock={dash.current}
        onReview={onReview}
        onFill={onFill}
        onChanged={onChanged}
        onPlanSaved={(p) => setPlan(p)}
      />

      {/* Row 1: Hero Orbital Now Card + Celestial Sun/Moon Day Timeline */}
      <section className="grid gap-5 xl:grid-cols-12">
        <HeroNowCard
          dash={dash}
          tasks={tasks}
          onChanged={onChanged}
          onFocus={onFocus}
          onPauseBlock={onPauseBlock}
          onCompleteBlock={onCompleteBlock}
          onChat={onChat}
          className="xl:col-span-4"
        />
        <div className="xl:col-span-8">
          <CelestialTimeline
            blocks={blocks}
            tasks={tasks}
            activity={activity}
            onChanged={onChanged}
            onFocus={onFocus}
            onPauseBlock={onPauseBlock}
            onCompleteBlock={onCompleteBlock}
            onFillGap={(hint) => (hint ? onChat(hint) : onFill())}
          />
        </div>
      </section>

      {/* Row 2: Today's Queue + Up Next / Life Orbit / Playbook + 7-Day Momentum (2 columns until the window is wide) */}
      <section className="grid gap-5 lg:grid-cols-2 2xl:grid-cols-12">
        <TodoList blocks={blocks} tasks={tasks} onChanged={onChanged} className="2xl:col-span-5" />
        <div className="flex flex-col gap-5 2xl:col-span-3">
          <UpNext blocks={dash.next} />
          <LifeOrbit blocks={blocks} />
          <PlaybookTodayCard
            playbook={playbook}
            onUpdated={(pb) => { setPlaybook(pb); onChanged(); }}
          />
        </div>
        <ActivityCard daily={daily} ins={ins} className="lg:col-span-2 2xl:col-span-4" />
      </section>

      {/* Row 3: Week Orbit + Insights & Goals */}
      <section className="grid gap-5 xl:grid-cols-12">
        <WeekSchedule version={version} className="xl:col-span-7" />
        <div className="flex flex-col gap-5 xl:col-span-5">
          <InsightsCard ins={ins} onReview={onReview} onChat={onChat} />
          <GoalsCard dash={dash} />
        </div>
      </section>
    </div>
  );
}

function CommandHeader({
  plan, st, blocks, currentBlock, onReview, onFill, onChanged, onPlanSaved,
}: {
  plan: DayPlan | null;
  st?: Insights["stats"];
  blocks: Block[];
  currentBlock: Block | null;
  onReview: () => void;
  onFill: () => void;
  onChanged: () => void;
  onPlanSaved: (p: DayPlan) => void;
}) {
  const [editStyle, setEditStyle] = useState(false);
  const cel = getCelestialState(new Date());
  const pctFocus = plan ? Math.min(100, (plan.focus_min / Math.max(1, plan.style.focus_cap_min)) * 100) : 0;

  const blocksPct = st && st.blocks_planned ? Math.min(100, Math.round((st.blocks_done / st.blocks_planned) * 100)) : 0;
  const focusCap = plan?.style.focus_cap_min ?? 360;
  const focusDonePct = st ? Math.min(100, Math.round((st.focus_today_min / Math.max(1, focusCap)) * 100)) : 0;

  return (
    <section
      className="tile relative overflow-hidden p-5"
      style={{
        background: `linear-gradient(135deg, color-mix(in srgb, ${cel.skyPalette.washA} 22%, var(--color-paper)), color-mix(in srgb, ${cel.skyPalette.washB} 14%, var(--color-paper)))`,
        borderColor: `color-mix(in srgb, ${cel.skyPalette.washA} 32%, var(--color-line))`,
      }}
    >
      {/* Subtle ambient celestial glow */}
      <div
        className="pointer-events-none absolute -right-20 -top-20 h-72 w-72 rounded-full opacity-25 blur-3xl"
        style={{ background: `radial-gradient(circle, ${cel.skyPalette.glow}, transparent 70%)` }}
      />

      <div className="relative grid gap-5 xl:grid-cols-12 xl:items-stretch">
        <div className="flex flex-col justify-center space-y-3 xl:col-span-5">
          <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
            <span>{new Date().toLocaleDateString([], { weekday: "long", day: "numeric", month: "long" })}</span>
            <span>·</span>
            <span className="inline-flex items-center gap-1.5 text-ink/85">
              <span className="h-1.5 w-1.5 rounded-full" style={{ background: cel.skyPalette.orb }} />
              {cel.phaseLabel} · {cel.nextEvent}
            </span>
          </div>

          <div className="flex flex-wrap items-baseline gap-3">
            <h1 className="font-display text-3xl font-semibold tracking-tight text-ink">{greeting()}.</h1>
            {plan && (
              <button
                onClick={() => setEditStyle((s) => !s)}
                className="inline-flex items-center gap-1.5 rounded-full border border-line bg-surface-2 px-2.5 py-1 text-[11px] text-muted transition hover:border-accent/40 hover:text-ink"
              >
                <SlidersHorizontal size={11} />
                {plan.style.break_min}m breaks · ≤{plan.style.max_block_min}m blocks · {hrs(plan.style.focus_cap_min)} cap
              </button>
            )}
          </div>

          {plan && (
            <p className="max-w-xl text-sm leading-relaxed text-ink/85">{plan.summary}</p>
          )}

          {plan && (
            <div className="flex max-w-md items-center gap-3 pt-0.5">
              <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-hover">
                <div
                  className={cn("h-full rounded-full transition-all duration-700", plan.overloaded ? "bg-tier1" : "bg-accent")}
                  style={{ width: `${pctFocus}%` }}
                />
              </div>
              <span className={cn("text-[11px] font-medium tabular-nums", plan.overloaded ? "text-tier1" : "text-muted")}>
                {hrs(plan.focus_min)} / {hrs(plan.style.focus_cap_min)} planned
              </span>
            </div>
          )}

          {plan && plan.since_review.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5 text-xs text-muted">
              <span>Adapted from last review:</span>
              {plan.since_review.map((c) => (
                <span key={c} className="rounded-full border border-line bg-surface-2 px-2 py-0.5 text-[11px] text-ink">
                  {c}
                </span>
              ))}
            </div>
          )}

          <div className="flex flex-wrap gap-2 pt-1">
            <Button size="sm" variant="outline" onClick={onFill}>
              <CalendarPlus size={13} /> Fill free time
            </Button>
            {plan?.review_due && !plan?.reviewed_today && (
              <Button size="sm" variant="primary" onClick={onReview}>
                <Moon size={13} /> How did today go?
              </Button>
            )}
          </div>
        </div>

        {/* Centerpiece: 180° Animated Solar & Lunar Orbit Dome */}
        <div className="mx-auto flex w-full max-w-[340px] flex-col justify-center xl:col-span-3 xl:max-w-none">
          <CelestialClockDial blocks={blocks} currentBlock={currentBlock} className="h-full" />
        </div>

        <div className="grid grid-cols-2 gap-3 xl:col-span-4">
          <Stat
            label="Focus today"
            value={st ? hrs(st.focus_today_min) : "–"}
            delta={st ? st.focus_today_min - st.focus_yesterday_min : 0}
            unit="m"
            sub={st ? `${focusDonePct}% of ${hrs(focusCap)} cap` : "waiting"}
            barPct={focusDonePct}
            barColor="var(--color-accent)"
          />
          <Stat
            label="Blocks done"
            value={st ? `${st.blocks_done}/${st.blocks_planned}` : "–"}
            sub={st ? `${blocksPct}% completed` : "today's blocks"}
            barPct={blocksPct}
            barColor="var(--color-s-progress)"
          />
          <Stat
            label="Streak"
            value={st ? `${st.streak_days}d` : "–"}
            icon={<Flame size={12} className="text-[#ff8a3d]" />}
            sub={st && st.streak_days > 0 ? "daily momentum" : "start today"}
            barPct={st ? Math.min(100, st.streak_days * 14) : 0}
            barColor="#ff8a3d"
          />
          <Stat
            label="Earned"
            value={st ? `${st.earned_today_min}m` : "–"}
            icon={<Star size={12} className="text-[#f6b93b]" />}
            sub="reward bank today"
            barPct={st ? Math.min(100, st.earned_today_min * 2) : 0}
            barColor="#f6b93b"
          />
        </div>
      </div>

      {plan && (plan.repeat_offer?.length ?? 0) > 0 && (
        <RepeatOfferBanner
          items={plan.repeat_offer!}
          onDone={() => {
            onChanged();
            void api<DayPlan>("/day/plan").then(onPlanSaved);
          }}
        />
      )}

      {plan && editStyle && (
        <StyleEditorPanel
          plan={plan}
          onSaved={(p) => {
            onPlanSaved(p);
            setEditStyle(false);
            onChanged();
          }}
        />
      )}
    </section>
  );
}

function Stat({ label, value, delta, unit, icon, sub, barPct, barColor }: {
  label: string; value: string; delta?: number; unit?: string; icon?: React.ReactNode;
  sub?: string; barPct?: number; barColor?: string;
}) {
  return (
    <div className="flex flex-col justify-between rounded-2xl border border-white/10 bg-paper/75 p-3.5 backdrop-blur-sm">
      <div className="space-y-1.5">
        <p className="tb-label flex items-center gap-1.5">{icon}{label}</p>
        <div className="flex flex-wrap items-baseline gap-1.5">
          <span className="tb-figure text-2xl text-ink">{value}</span>
          {delta !== undefined && delta !== 0 && (
            <span
              className={cn(
                "rounded-full px-1.5 py-0.5 text-[10px] font-semibold tabular-nums",
                delta > 0 ? "bg-s-progress/15 text-s-progress" : "bg-s-missed/15 text-s-missed",
              )}
            >
              {delta > 0 ? "+" : ""}{delta}{unit}
            </span>
          )}
        </div>
      </div>
      <div className="mt-3 space-y-1">
        {barPct !== undefined && (
          <div className="h-1 w-full overflow-hidden rounded-full bg-hover">
            <div className="h-full rounded-full transition-all duration-700" style={{ width: `${barPct}%`, background: barColor }} />
          </div>
        )}
        {sub && <p className="truncate text-[10.5px] text-muted">{sub}</p>}
      </div>
    </div>
  );
}

// Hero Now Card: Live SVG orbital countdown ring, interactive subtasks, status glow, and instant controls.
function HeroNowCard({
  dash, tasks, onChanged, onFocus, onPauseBlock, onCompleteBlock, onChat, className,
}: {
  dash: Dashboard;
  tasks: Record<number, Task>;
  onChanged: () => void;
  onFocus: () => void;
  onPauseBlock: (b: Block) => void;
  onCompleteBlock: (b: Block) => void;
  onChat: (prefill: string) => void;
  className?: string;
}) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, []);

  const b = dash.current;
  const task = b?.task_id ? tasks[b.task_id] : undefined;
  const st = b ? blockStatus(b, new Date(now)) : null;
  const color = st ? STATUS[st].color : "var(--color-accent)";

  const startMs = b ? new Date(b.start_at).getTime() : 0;
  const endMs = b ? new Date(b.end_at).getTime() : 1;
  const totalMs = Math.max(1, endMs - startMs);
  const leftMs = b ? Math.max(0, endMs - now) : 0;
  const pct = b ? Math.max(0, Math.min(100, ((now - startMs) / totalMs) * 100)) : 0;
  const mm = String(Math.floor(leftMs / 60_000)).padStart(2, "0");
  const ss = String(Math.floor((leftMs % 60_000) / 1000)).padStart(2, "0");

  const steps = task?.checklist ?? [];
  const doneSteps = steps.filter((s) => s.done).length;

  const toggleStep = async (stepId: string) => {
    if (!task) return;
    await api(`/tasks/${task.id}`, {
      method: "PATCH",
      json: { checklist: steps.map((x) => (x.id === stepId ? { ...x, done: !x.done } : x)) },
    });
    onChanged();
  };

  const open = () => {
    if (b?.task_id) openTaskPage(b.task_id);
    else if (b?.kind === "goal" && dash.focus && "goal" in dash.focus && dash.focus.goal) openGoalPage(dash.focus.goal.slug);
  };

  return (
    <div
      className={cn(
        "tile relative flex flex-col overflow-hidden p-5",
        st === "progress" && "glow-progress",
        st === "paused" && "glow-paused",
        st === "missed" && "glow-missed",
        className,
      )}
      style={{
        background: st ? tint(st, 9) : undefined,
        borderColor: st ? `color-mix(in srgb, ${color} 42%, var(--color-line))` : undefined,
      }}
    >
      <div
        className="pointer-events-none absolute -right-16 -top-16 h-48 w-48 rounded-full opacity-20 blur-3xl"
        style={{ background: color }}
      />

      <div className="relative flex items-center justify-between gap-2">
        <span className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-wider" style={{ color }}>
          <span className={cn("h-2 w-2 rounded-full", st === "progress" && "animate-pulse")} style={{ background: color }} />
          {b ? STATUS[st!].label : "Standby"}
        </span>
        {b && (
          <div className="flex items-center gap-1.5">
            {b.status === "active" && (
              <button
                onClick={onFocus}
                title="Focus mode"
                className="grid h-7 w-7 place-items-center rounded-lg border border-line bg-paper/70 text-muted transition hover:border-accent/40 hover:text-accent"
              >
                <Maximize2 size={13} />
              </button>
            )}
            <button
              onClick={open}
              title="Open details"
              className="grid h-7 w-7 place-items-center rounded-lg border border-line bg-paper/70 text-muted transition hover:border-accent/40 hover:text-ink"
            >
              <ArrowUpRight size={14} />
            </button>
          </div>
        )}
      </div>

      {b ? (
        <div className="relative mt-4 flex flex-1 flex-col gap-4">
          {/* Orbital ring + title */}
          <div className="flex items-center gap-4">
            <div className="relative h-24 w-24 shrink-0">
              <svg viewBox="0 0 36 36" className="h-full w-full -rotate-90">
                <circle
                  cx="18" cy="18" r="15.9155"
                  fill="none"
                  stroke="var(--color-line)"
                  strokeWidth="2.2"
                />
                <circle
                  cx="18" cy="18" r="15.9155"
                  fill="none"
                  stroke={color}
                  strokeWidth="2.4"
                  strokeLinecap="round"
                  strokeDasharray={`${pct}, 100`}
                />
              </svg>
              <div className="absolute inset-0 flex flex-col items-center justify-center">
                <span className="font-mono text-lg font-bold tabular-nums leading-none text-ink">
                  {mm}:{ss}
                </span>
                <span className="mt-0.5 text-[9px] uppercase tracking-wider text-muted">left</span>
              </div>
            </div>

            <div className="min-w-0 flex-1">
              <button onClick={open} className="text-left">
                <h2 className="line-clamp-2 text-lg font-semibold leading-snug text-ink hover:underline">{b.title}</h2>
              </button>
              <p className="mt-1 font-mono text-[11px] tabular-nums text-muted">
                {hm(b.start_at)}–{hm(b.end_at)}
                {steps.length > 0 && ` · ${doneSteps}/${steps.length} steps`}
              </p>
              {task?.deadline && (
                <p className="mt-0.5 text-[11px] text-muted">
                  Due {new Date(task.deadline).toLocaleDateString([], { weekday: "short", day: "numeric", month: "short" })}
                </p>
              )}
            </div>
          </div>

          {task?.why && (
            <p className="flex items-start gap-1.5 rounded-xl border border-line/70 bg-paper/55 px-3 py-2 text-xs text-ink/85">
              <Target size={13} className="mt-0.5 shrink-0 text-goal" />
              <span className="line-clamp-2">{task.why}</span>
            </p>
          )}

          {/* Interactive inline subtasks */}
          {steps.length > 0 && (
            <div className="space-y-1 rounded-xl border border-line/60 bg-paper/45 p-2.5">
              <p className="px-1 text-[10px] font-semibold uppercase tracking-wider text-muted">
                Steps ({doneSteps}/{steps.length})
              </p>
              <ul className="max-h-28 space-y-1 overflow-y-auto">
                {steps.slice(0, 5).map((s) => (
                  <li key={s.id}>
                    <button
                      onClick={() => void toggleStep(s.id)}
                      className="flex w-full items-center gap-2 rounded-lg px-1.5 py-1 text-left text-xs transition hover:bg-hover"
                    >
                      {s.done ? (
                        <CheckCircle2 size={14} className="shrink-0 text-s-progress" />
                      ) : (
                        <Circle size={14} className="shrink-0 text-muted" />
                      )}
                      <span className={cn("truncate", s.done && "text-muted line-through")}>{s.title}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {/* Action bar */}
          <div className="mt-auto flex flex-wrap gap-2 pt-1">
            {b.status === "planned" && (
              <button
                onClick={() => api(`/blocks/${b.id}/start`, { method: "POST" }).then(onChanged)}
                className="flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold text-black transition hover:brightness-110"
                style={{ background: "var(--color-s-progress)" }}
              >
                <Play size={13} /> Start block
              </button>
            )}
            {b.status === "active" && b.task_id && (
              <button
                onClick={() => onPauseBlock(b)}
                className="flex items-center gap-1.5 rounded-xl border border-line bg-paper/80 px-3 py-2 text-xs font-medium text-ink transition hover:border-s-paused/50"
              >
                <Pause size={13} /> Pause
              </button>
            )}
            {(b.status === "active" || b.status === "planned") && (
              <button
                onClick={() => onCompleteBlock(b)}
                className="flex items-center gap-1.5 rounded-xl border border-line bg-paper/80 px-3 py-2 text-xs font-medium text-ink transition hover:border-s-progress/50"
              >
                <Square size={12} /> Complete
              </button>
            )}
            {b.task_id && (
              <button
                onClick={() => openTaskPage(b.task_id!)}
                className="ml-auto flex items-center gap-1 rounded-xl border border-line bg-paper/60 px-3 py-2 text-xs text-muted transition hover:text-ink"
              >
                <MessageCircle size={13} /> Chat
              </button>
            )}
          </div>
        </div>
      ) : (
        <div className="relative mt-auto flex flex-1 flex-col justify-between gap-4 pt-6">
          <div className="space-y-1.5">
            <p className="text-lg font-semibold text-ink">
              {dash.next[0] ? `Next: ${dash.next[0].title}` : "Clear horizon"}
            </p>
            <p className="text-xs text-muted">
              {dash.next[0]
                ? `Starts at ${hm(dash.next[0].start_at)} · click any gap on the timeline to fill it.`
                : "No blocks scheduled right now. Ask Tempus to map your next hours."}
            </p>
          </div>
          <div className="flex gap-2">
            {dash.next[0]?.status === "planned" && (
              <button
                onClick={() => api(`/blocks/${dash.next[0].id}/start`, { method: "POST" }).then(onChanged)}
                className="flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold text-black"
                style={{ background: "var(--color-s-progress)" }}
              >
                <Play size={13} /> Start early
              </button>
            )}
            <Button size="sm" variant="soft" onClick={() => onChat("Plan my next few hours")}>
              <Sparkles size={13} /> Ask Tempus
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}

function UpNext({ blocks }: { blocks: Block[] }) {
  return (
    <div className="tile flex flex-col gap-2.5 p-4">
      <p className="flex items-center justify-between text-sm font-semibold">
        Up next
        <Timer size={14} className="text-muted" />
      </p>
      {blocks.length === 0 && <p className="text-xs text-muted">Nothing queued next.</p>}
      {blocks.slice(0, 3).map((b) => (
        <button
          key={b.id}
          onClick={() => (b.task_id ? openTaskPage(b.task_id) : b.goal_slug ? openGoalPage(b.goal_slug) : undefined)}
          className="group flex items-center gap-2.5 rounded-xl border border-line/60 bg-surface-2/70 px-3 py-2 text-left transition hover:border-accent/40 hover:bg-hover"
        >
          <span className="h-7 w-1 shrink-0 rounded-full" style={{ background: areaColor(b.area) }} />
          <span className="min-w-0 flex-1">
            <span className="block truncate text-xs font-medium text-ink">{b.title}</span>
            <span className="font-mono text-[10px] text-muted">
              {isoDay(new Date(b.start_at)) !== isoDay(new Date()) ? `${new Date(b.start_at).toLocaleDateString([], { weekday: "short" })} ` : ""}
              {hm(b.start_at)}–{hm(b.end_at)} · {b.kind === "goal" ? "Goal" : AREA_LABEL[areaOf(b.area)]}
            </span>
          </span>
          {b.task_id && <ArrowUpRight size={13} className="text-muted opacity-0 transition group-hover:opacity-100" />}
        </button>
      ))}
    </div>
  );
}

// Life Orbit: proportional allocation of today's scheduled work across life areas.
function LifeOrbit({ blocks }: { blocks: Block[] }) {
  const work = blocks.filter((b) => b.kind !== "routine" && b.status !== "superseded");
  const byArea = useMemo(() => {
    const map: Record<string, number> = {};
    for (const b of work) {
      const a = areaOf(b.area);
      const min = Math.max(0, (new Date(b.end_at).getTime() - new Date(b.start_at).getTime()) / 60000);
      map[a] = (map[a] ?? 0) + min;
    }
    return AREAS
      .map((a) => ({ area: a, minutes: Math.round(map[a] ?? 0) }))
      .filter((x) => x.minutes > 0)
      .sort((a, b) => b.minutes - a.minutes);
  }, [work]);

  const total = byArea.reduce((s, x) => s + x.minutes, 0);
  if (total === 0) return null;

  return (
    <div className="tile space-y-2.5 p-4">
      <div className="flex items-center justify-between">
        <p className="text-sm font-semibold">Life orbit today</p>
        <span className="font-mono text-[11px] tabular-nums text-muted">{hrs(total)}</span>
      </div>
      <div className="flex h-2 overflow-hidden rounded-full bg-wash">
        {byArea.map((x) => (
          <div
            key={x.area}
            title={`${AREA_LABEL[x.area]}: ${mins(x.minutes)}`}
            style={{ width: `${(x.minutes / total) * 100}%`, background: areaColor(x.area) }}
          />
        ))}
      </div>
      <div className="flex flex-wrap gap-x-3 gap-y-1">
        {byArea.map((x) => (
          <span key={x.area} className="flex items-center gap-1.5 text-[11px] text-muted">
            <span className="h-2 w-2 rounded-full" style={{ background: areaColor(x.area) }} />
            <span className="text-ink/85">{AREA_LABEL[x.area]}</span>
            <span className="font-mono tabular-nums">{mins(x.minutes)}</span>
          </span>
        ))}
      </div>
    </div>
  );
}

function PlaybookTodayCard({
  playbook, onUpdated,
}: {
  playbook: Playbook | null;
  onUpdated: (pb: Playbook) => void;
}) {
  const [busy, setBusy] = useState(false);
  const exp = playbook?.today;
  if (!exp) return null;

  const answer = async (ans: "ok" | "not_today" | "not_for_me") => {
    setBusy(true);
    try {
      const next = await api<Playbook>("/playbook/today", { json: { answer: ans } });
      onUpdated(next);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      className="tile space-y-2 p-4"
      style={{ borderColor: "color-mix(in srgb, var(--color-accent) 32%, var(--color-line))" }}
    >
      <p className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-accent">
        <FlaskConical size={12} /> Today's experiment
      </p>
      <button
        disabled={!exp.task_id}
        onClick={() => exp.task_id && openTaskPage(exp.task_id)}
        className="text-left text-xs font-medium leading-snug text-ink enabled:hover:underline"
      >
        {exp.label}
      </button>
      {exp.answer ? (
        <p className="text-[11px] text-muted">{exp.answer === "ok" ? "Active in today's plan." : "Skipped for today."}</p>
      ) : (
        <div className="flex flex-wrap gap-1.5 pt-1">
          <Button size="sm" variant="primary" disabled={busy} onClick={() => void answer("ok")}>Sounds good</Button>
          <Button size="sm" variant="ghost" disabled={busy} onClick={() => void answer("not_today")}>Not today</Button>
        </div>
      )}
    </div>
  );
}

// 7-day activity telemetry with dark-mode-native delta badges and hover readout.
function ActivityCard({ daily, ins, className }: { daily: Daily | null; ins: Insights | null; className?: string }) {
  const days = daily?.days ?? [];
  const top = Math.max(60, ...days.map((d) => Math.max(d.planned_min, d.done_min)));
  const unit = Math.max(10, Math.ceil(top / 12 / 10) * 10);
  const todayIso = isoDay(new Date());
  const wk = ins?.stats;
  const change =
    wk && wk.last_week_focus_min
      ? Math.round(((wk.week_focus_min - wk.last_week_focus_min) / wk.last_week_focus_min) * 100)
      : null;

  return (
    <div className={cn("tile flex flex-col p-5", className)}>
      <div className="flex items-start justify-between gap-2">
        <div>
          <p className="text-sm font-semibold">7-day momentum</p>
          <p className="text-xs text-muted">Planned vs. done focus</p>
        </div>
        {change !== null && (
          <span
            className={cn(
              "flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium tabular-nums",
              change >= 0 ? "bg-s-progress/15 text-s-progress" : "bg-s-missed/15 text-s-missed",
            )}
          >
            <TrendingUp size={11} /> {change >= 0 ? "+" : ""}{change}%
          </span>
        )}
      </div>

      <div className="mt-4 flex items-baseline gap-5 border-b border-line/70 pb-3">
        <div>
          <p className="tb-figure text-xl">{wk ? hrs(wk.week_focus_min) : "–"}</p>
          <p className="text-[11px] text-muted">this week</p>
        </div>
        <div>
          <p className="tb-figure text-xl text-muted">{wk ? hrs(wk.last_week_focus_min) : "–"}</p>
          <p className="text-[11px] text-muted">last week</p>
        </div>
      </div>

      <DotColumns
        className="mt-4 flex-1"
        rows={12}
        unit={unit}
        highlight={todayIso}
        columns={days.map((d) => ({
          key: d.date,
          label: new Date(`${d.date}T12:00:00`).toLocaleDateString([], { weekday: "short" }),
          title: `${d.date}: planned ${mins(d.planned_min)}, done ${mins(d.done_min)}`,
          segs: [
            { value: d.done_min, color: d.date === todayIso ? "var(--color-accent)" : "color-mix(in srgb, var(--color-accent) 70%, transparent)" },
            { value: Math.max(0, d.planned_min - d.done_min), color: "color-mix(in srgb, var(--color-accent) 22%, transparent)" },
          ],
        }))}
      />
      <div className="mt-3 flex items-center gap-3 font-mono text-[9.5px] uppercase tracking-wider text-muted">
        <span className="flex items-center gap-1"><span className="h-1.5 w-1.5 rounded-full bg-accent" /> done</span>
        <span className="flex items-center gap-1"><span className="h-1.5 w-1.5 rounded-full bg-accent/25" /> planned</span>
        <span className="ml-auto">1 dot = {mins(unit)}</span>
      </div>
    </div>
  );
}

// Week Orbit: SVG progress ring per day + clickable day blocks list.
function WeekSchedule({ version, className }: { version: number; className?: string }) {
  const start = useMemo(() => {
    const d = new Date();
    d.setHours(0, 0, 0, 0);
    d.setDate(d.getDate() - ((d.getDay() + 6) % 7));
    return d;
  }, []);
  const [sel, setSel] = useState(isoDay(new Date()));
  const [week, setWeek] = useState<Block[]>([]);

  useEffect(() => {
    const end = new Date(start);
    end.setDate(end.getDate() + 7);
    api<Block[]>(`/schedule?start=${encodeURIComponent(start.toISOString())}&end=${encodeURIComponent(end.toISOString())}`)
      .then(setWeek)
      .catch(() => undefined);
  }, [start, version]);

  const days = Array.from({ length: 7 }, (_, i) => {
    const d = new Date(start);
    d.setDate(d.getDate() + i);
    return d;
  });
  const ofDay = (iso: string) => week.filter((b) => isoDay(new Date(b.start_at)) === iso && b.kind !== "routine");
  const list = ofDay(sel);

  return (
    <div className={cn("tile p-5", className)}>
      <div className="mb-4 flex items-center justify-between">
        <p className="text-sm font-semibold">Week orbit</p>
        <span className="rounded-full border border-line bg-surface-2 px-3 py-1 text-[11px] text-muted">
          {start.toLocaleDateString([], { month: "long" })}
        </span>
      </div>

      <div className="grid gap-5 md:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)]">
        <div className="grid grid-cols-7 gap-1.5 text-center">
          {days.map((d) => {
            const iso = isoDay(d);
            const bs = ofDay(iso);
            const done = bs.filter((b) => b.status === "done").length;
            const ratio = bs.length ? done / bs.length : 0;
            const isSel = sel === iso;
            return (
              <button key={iso} onClick={() => setSel(iso)} className="flex flex-col items-center gap-1.5">
                <span className="text-[10px] text-muted">{d.toLocaleDateString([], { weekday: "short" })}</span>
                <span className="relative grid h-11 w-11 place-items-center">
                  <svg viewBox="0 0 36 36" className="absolute inset-0 h-full w-full -rotate-90">
                    <circle cx="18" cy="18" r="15.9" fill="none" stroke="var(--color-line)" strokeWidth="2.2" />
                    {bs.length > 0 && (
                      <circle
                        cx="18" cy="18" r="15.9" fill="none"
                        stroke={isSel ? "var(--color-accent)" : "var(--color-s-done)"}
                        strokeWidth="2.4"
                        strokeLinecap="round"
                        strokeDasharray={`${Math.max(10, ratio * 100)}, 100`}
                      />
                    )}
                  </svg>
                  <span
                    className={cn(
                      "grid h-8 w-8 place-items-center rounded-full text-xs font-medium tabular-nums transition",
                      isSel ? "bg-accent text-on-accent" : bs.length ? "text-ink" : "text-muted",
                    )}
                  >
                    {d.getDate()}
                  </span>
                </span>
                <span className="text-[10px] tabular-nums text-muted">{bs.length ? `${bs.length}` : "·"}</span>
              </button>
            );
          })}
        </div>

        <div className="space-y-1.5">
          {list.length === 0 && (
            <p className="rounded-xl border border-dashed border-line p-4 text-xs text-muted">Nothing planned on this day.</p>
          )}
          {list.slice(0, 6).map((b) => {
            const st = blockStatus(b);
            return (
              <button
                key={b.id}
                onClick={() => (b.task_id ? openTaskPage(b.task_id) : b.goal_slug ? openGoalPage(b.goal_slug) : undefined)}
                className="flex w-full items-center gap-2.5 rounded-xl border border-line/60 bg-surface-2/60 px-3 py-2 text-left transition hover:border-accent/40 hover:bg-hover"
              >
                <span className="w-11 shrink-0 font-mono text-[11px] tabular-nums text-muted">{hm(b.start_at)}</span>
                <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: STATUS[st].color }} />
                <span className={cn("flex-1 truncate text-xs font-medium", b.status === "done" && "text-muted line-through")}>
                  {b.title}
                </span>
                <span className="h-2 w-2 shrink-0 rounded-full opacity-80" style={{ background: areaColor(b.area) }} />
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
}

function TodoList({
  blocks, tasks, onChanged, className,
}: {
  blocks: Block[];
  tasks: Record<number, Task>;
  onChanged: () => void;
  className?: string;
}) {
  const ids = [...new Set(blocks.filter((b) => b.task_id).map((b) => b.task_id!))];
  const list = ids.map((id) => tasks[id]).filter(Boolean);
  const done = (t: Task) => t.status === "done";

  return (
    <div className={cn("tile flex flex-col p-5", className)}>
      <div className="mb-3 flex items-center justify-between">
        <div>
          <p className="text-sm font-semibold">Today's queue</p>
          <p className="text-xs text-muted">Tasks on today's schedule</p>
        </div>
        <span className="rounded-full border border-line bg-surface-2 px-2.5 py-0.5 font-mono text-xs tabular-nums text-muted">
          {list.filter(done).length}/{list.length}
        </span>
      </div>

      {list.length === 0 && <p className="py-4 text-xs text-muted">Nothing on today's queue yet.</p>}

      <ul className="space-y-1.5">
        {list.slice(0, 8).map((t) => {
          const steps = t.checklist ?? [];
          const doneSteps = steps.filter((s) => s.done).length;
          return (
            <li
              key={t.id}
              className="flex items-center gap-3 rounded-xl border border-line/50 bg-surface-2/50 px-3 py-2.5 transition hover:border-line hover:bg-hover/70"
            >
              <span
                className="grid h-8 w-8 shrink-0 place-items-center rounded-lg text-[10px] font-bold text-black"
                style={{ background: areaColor(t.area) }}
              >
                {AREA_LABEL[areaOf(t.area)].slice(0, 2).toUpperCase()}
              </span>
              <button onClick={() => openTaskPage(t.id)} className="min-w-0 flex-1 text-left">
                <span className={cn("block truncate text-sm font-medium text-ink", done(t) && "text-muted line-through")}>
                  {t.title}
                </span>
                <span className="block truncate text-[11px] text-muted">
                  {steps.length ? `${doneSteps}/${steps.length} steps · ` : ""}
                  {t.why || `${mins(t.remaining_min)} left`}
                </span>
              </button>
              <button
                title={done(t) ? "Done" : "Mark done"}
                disabled={done(t)}
                onClick={() => api(`/tasks/${t.id}`, { method: "PATCH", json: { status: "done" } }).then(onChanged)}
                className={cn(
                  "grid h-6 w-6 shrink-0 place-items-center rounded-full border transition",
                  done(t)
                    ? "border-s-done bg-s-done text-black"
                    : "border-line text-transparent hover:border-accent hover:text-accent",
                )}
              >
                <Check size={12} />
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function InsightsCard({
  ins, onReview, onChat,
}: {
  ins: Insights | null;
  onReview: () => void;
  onChat: (t: string) => void;
}) {
  const icon = (k: string) =>
    ({ trend: TrendingUp, plan: Check, energy: Zap, friction: Lightbulb, balance: Sparkles, experiment: Sparkles }[k] ?? Sparkles);

  return (
    <div className="tile p-5">
      <div className="mb-3 flex items-start justify-between gap-3">
        <div>
          <p className="flex items-center gap-1.5 text-sm font-semibold">
            <Sparkles size={14} className="text-accent" /> Insights & feedback
          </p>
          <p className="text-xs text-muted">{ins?.headline ?? "Learning how your days go…"}</p>
        </div>
        <button
          onClick={onReview}
          className="shrink-0 rounded-full bg-accent-soft px-3 py-1 text-[11px] font-medium text-accent transition hover:bg-accent hover:text-on-accent"
        >
          Review
        </button>
      </div>

      <ul className="grid gap-2 sm:grid-cols-2">
        {(ins?.points ?? []).slice(0, 4).map((p, i) => {
          const I = icon(p.kind);
          return (
            <li key={i} className="flex gap-2 rounded-xl border border-line/50 bg-surface-2/60 p-2.5 text-xs leading-snug">
              <I size={13} className="mt-0.5 shrink-0 text-accent" />
              <span>{p.text}</span>
            </li>
          );
        })}
        {ins && ins.points.length === 0 && (
          <li className="text-xs text-muted sm:col-span-2">Finish a few blocks and Tempus starts surfacing patterns.</li>
        )}
      </ul>

      {ins?.last_review && (
        <div className="mt-3 rounded-xl border border-line/70 bg-wash/60 p-3 text-xs">
          <p className="text-[11px] text-muted">
            Last review ({new Date(`${ins.last_review.day}T12:00`).toLocaleDateString([], { weekday: "long" })},{" "}
            {"★".repeat(ins.last_review.rating)})
          </p>
          {ins.last_review.reply && <p className="mt-1 text-ink/90">{ins.last_review.reply}</p>}
        </div>
      )}

      <div className="mt-3 flex items-center justify-between gap-2">
        <div className="flex items-end gap-1" title="Your day ratings, last two weeks">
          {(ins?.ratings ?? []).map((r) => (
            <span key={r.day} className="w-2 rounded-full bg-accent/70" style={{ height: `${5 + r.rating * 4}px` }} />
          ))}
        </div>
        <button
          onClick={() => onChat("Look at how my last week went and suggest what to change.")}
          className="text-[11px] text-accent hover:underline"
        >
          Ask for weekly review →
        </button>
      </div>
    </div>
  );
}

function GoalsCard({ dash }: { dash: Dashboard }) {
  const goals = dash.goals.filter((g) => g.kind === "habit");
  return (
    <div className="tile p-5">
      <p className="mb-3 text-sm font-semibold">Long-term goals</p>
      {goals.length === 0 && (
        <p className="text-xs text-muted">No goals yet. Tell Tempus in Assistant what you want to build.</p>
      )}
      <div className="space-y-3">
        {goals.map((g) => (
          <button key={g.slug} onClick={() => openGoalPage(g.slug)} className="block w-full space-y-1.5 text-left">
            <span className="flex justify-between text-xs">
              <span className="font-medium text-ink">{g.title}</span>
              <span className="font-mono tabular-nums text-muted">{Math.round(g.odds.p_hit_target * 100)}% on track</span>
            </span>
            <span className="block h-1.5 overflow-hidden rounded-full bg-wash">
              <span
                className="block h-full rounded-full"
                style={{ width: `${Math.round(g.odds.mean * 100)}%`, background: areaColor(g.area) }}
              />
            </span>
          </button>
        ))}
      </div>
    </div>
  );
}

function StyleEditorPanel({ plan, onSaved }: { plan: DayPlan; onSaved: (p: DayPlan) => void }) {
  const [v, setV] = useState(plan.style);
  const field = (k: keyof DayPlan["style"], label: string, min: number, max: number) => (
    <label className="flex items-center gap-2 text-xs">
      <span className="w-28 text-muted">{label}</span>
      <Input type="number" min={min} max={max} className="w-20" value={v[k]} onChange={(e) => setV({ ...v, [k]: Number(e.target.value) })} />
      <span className="text-muted">min</span>
    </label>
  );
  return (
    <div className="mt-4 space-y-2 rounded-xl border border-line bg-surface-2 p-3">
      <p className="text-xs text-muted">Your reviews nudge these each evening. Adjust anytime.</p>
      <div className="flex flex-wrap gap-4">
        {field("break_min", "Breaks between", 0, 30)}
        {field("max_block_min", "Longest block", 25, 120)}
        {field("focus_cap_min", "Daily focus cap", 60, 600)}
      </div>
      <Button
        size="sm"
        variant="primary"
        onClick={() => api("/day/style", { method: "PUT", json: v }).then(() => api<DayPlan>("/day/plan").then(onSaved))}
      >
        Save
      </Button>
    </div>
  );
}

function RepeatOfferBanner({ items, onDone }: { items: NonNullable<DayPlan["repeat_offer"]>; onDone: () => void }) {
  const [keep, setKeep] = useState<number[]>(items.map((_, i) => i));
  const [done, setDone] = useState(false);
  if (done) return <p className="mt-3 text-xs text-muted">Added to tomorrow ✓</p>;
  return (
    <div className="rise mt-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-surface-2 p-3">
      <div className="space-y-1">
        <p className="text-xs font-semibold text-ink">Same again tomorrow?</p>
        <div className="flex flex-wrap gap-1.5">
          {items.map((it, i) => (
            <label
              key={i}
              className={cn(
                "flex cursor-pointer items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px]",
                keep.includes(i) ? "border-accent bg-accent-soft text-accent" : "border-line text-muted",
              )}
            >
              <input
                type="checkbox"
                className="sr-only"
                checked={keep.includes(i)}
                onChange={(e) => setKeep((k) => (e.target.checked ? [...k, i] : k.filter((x) => x !== i)))}
              />
              {it.label}
            </label>
          ))}
        </div>
      </div>
      <div className="flex gap-2">
        <Button
          size="sm"
          variant="primary"
          disabled={keep.length === 0}
          onClick={() => api("/day/repeat", { json: { items: items.filter((_, i) => keep.includes(i)) } }).then(() => { setDone(true); onDone(); })}
        >
          Repeat {keep.length}
        </Button>
        <Button size="sm" variant="ghost" onClick={() => setDone(true)}>Skip</Button>
      </div>
    </div>
  );
}
