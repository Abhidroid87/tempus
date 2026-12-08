import { FlaskConical, Moon, SlidersHorizontal, Sparkles } from "lucide-react";
import { useEffect, useState } from "react";
import type { Block } from "../api";
import { api, hm } from "../api";
import { areaColor } from "../lib/areas";
import { openTaskPage } from "../lib/router";
import { Button, Input, cn } from "./ui";

export interface DayPlan {
  date: string; focus_min: number; blocks: number; tasks: string[]; overloaded: boolean; summary: string;
  since_review: string[]; reviewed_today: boolean; review_due: boolean;
  experiment?: { id: number; task_id: number | null; label: string } | null;
  repeat_offer?: { title: string; minutes: number; area: string; start_at: string; label: string }[];
  last_review: { day: string; rating: number; tags: string[] } | null;
  style: { break_min: number; max_block_min: number; focus_cap_min: number };
}

const greeting = () => { const h = new Date().getHours(); return h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening"; };
const hours = (m: number) => (m >= 60 ? `${Math.floor(m / 60)}h${m % 60 ? ` ${m % 60}m` : ""}` : `${m}m`);

// The top of Today: the day Tempus planned, in plain words, shaped by your last review. The ribbon
// shows today's task blocks with the breaks between them; the evening prompt asks how it felt.
export function YourDay({ blocks, version, onReview, onChanged }: { blocks: Block[]; version: number; onReview: () => void; onChanged: () => void }) {
  const [plan, setPlan] = useState<DayPlan | null>(null);
  const [edit, setEdit] = useState(false);
  useEffect(() => { api<DayPlan>("/day/plan").then(setPlan).catch(() => undefined); }, [version]);
  if (!plan) return null;
  const pct = Math.min(100, (plan.focus_min / plan.style.focus_cap_min) * 100);
  const work = blocks.filter((b) => b.kind !== "routine").sort((a, b) => a.start_at.localeCompare(b.start_at));
  const first = work[0] ? new Date(work[0].start_at).getTime() : 0;
  const last = work.length ? new Date(work[work.length - 1].end_at).getTime() : 1;
  const span = Math.max(1, last - first);
  return (
    <section className="relative overflow-hidden rounded-2xl border border-line bg-gradient-to-br from-accent/10 via-paper to-goal/10 p-5">
      <div className="flex flex-wrap items-start gap-3">
        <div className="min-w-0 flex-1 space-y-1.5">
          <p className="flex items-center gap-1.5 text-xs font-medium uppercase tracking-wide text-accent"><Sparkles size={12} /> Your day, planned by Tempus</p>
          <h2 className="font-display text-2xl">{greeting()}.</h2>
          <p className="max-w-2xl text-sm leading-relaxed">{plan.summary}</p>
          {plan.experiment && (
            <button onClick={() => plan.experiment?.task_id && openTaskPage(plan.experiment.task_id)}
              className="flex items-center gap-1.5 rounded-xl border border-dashed border-goal/50 bg-paper/70 px-2.5 py-1.5 text-left text-xs">
              <FlaskConical size={13} className="shrink-0 text-goal" /> {plan.experiment.label}
            </button>
          )}
          {plan.since_review.length > 0 && (
            <p className="flex flex-wrap items-center gap-1.5 text-xs text-muted">
              Changed after your last review:
              {plan.since_review.map((c) => <span key={c} className="rounded-full bg-paper/80 px-2 py-0.5 text-ink">{c}</span>)}
            </p>
          )}
        </div>
        <div className="flex flex-col items-end gap-2">
          {plan.review_due && !plan.reviewed_today && (
            <Button variant="primary" onClick={onReview}><Moon size={14} /> How did today go?</Button>
          )}
          <button onClick={() => setEdit(!edit)} className="flex items-center gap-1 rounded-aw px-2 py-1 text-xs text-muted hover:bg-hover">
            <SlidersHorizontal size={12} /> {plan.style.break_min}m breaks · ≤{plan.style.max_block_min}m blocks · {hours(plan.style.focus_cap_min)} target
          </button>
        </div>
      </div>

      <div className="mt-4 space-y-1">
        <div className="flex justify-between text-xs text-muted">
          <span>{hours(plan.focus_min)} of focus planned</span>
          <span className={cn(plan.overloaded && "font-medium text-tier1")}>target {hours(plan.style.focus_cap_min)}</span>
        </div>
        <div className="h-2 overflow-hidden rounded-full bg-paper/80">
          <div className={cn("h-full rounded-full transition-all duration-700", plan.overloaded ? "bg-tier1" : "bg-accent")} style={{ width: `${pct}%` }} />
        </div>
      </div>

      {work.length > 0 && (
        <div className="relative mt-3 h-9" aria-label="Today's blocks">
          {work.map((b) => {
            const l = ((new Date(b.start_at).getTime() - first) / span) * 100;
            const w = ((new Date(b.end_at).getTime() - new Date(b.start_at).getTime()) / span) * 100;
            return (
              <div key={b.id} title={`${hm(b.start_at)}–${hm(b.end_at)} ${b.title}`}
                className={cn("absolute top-0 flex h-9 items-center overflow-hidden rounded-md px-1.5 text-[11px] text-white rise",
                  b.status === "done" && "opacity-50")}
                style={{ left: `${l}%`, width: `calc(${w}% - 2px)`, background: areaColor(b.area) }}>
                <span className="truncate">{b.title}</span>
              </div>
            );
          })}
          <div className="absolute -bottom-4 left-0 text-[10px] text-muted">{hm(work[0].start_at)}</div>
          <div className="absolute -bottom-4 right-0 text-[10px] text-muted">{hm(work[work.length - 1].end_at)}</div>
        </div>
      )}

      {(plan.repeat_offer?.length ?? 0) > 0 && <RepeatOffer items={plan.repeat_offer!} onDone={() => { onChanged(); void api<DayPlan>("/day/plan").then(setPlan); }} />}
      {edit && <StyleEditor plan={plan} onSaved={(p) => { setPlan(p); setEdit(false); onChanged(); }} />}
    </section>
  );
}

function StyleEditor({ plan, onSaved }: { plan: DayPlan; onSaved: (p: DayPlan) => void }) {
  const [v, setV] = useState(plan.style);
  const field = (k: keyof DayPlan["style"], label: string, min: number, max: number) => (
    <label className="flex items-center gap-2 text-xs">
      <span className="w-28 text-muted">{label}</span>
      <Input type="number" min={min} max={max} className="w-20" value={v[k]} onChange={(e) => setV({ ...v, [k]: Number(e.target.value) })} />
      <span className="text-muted">min</span>
    </label>
  );
  return (
    <div className="mt-6 space-y-2 rounded-aw bg-paper/80 p-3">
      <p className="text-xs text-muted">Your reviews adjust these a little each evening. You can also set them yourself.</p>
      {field("break_min", "Breaks between", 0, 30)}
      {field("max_block_min", "Longest block", 25, 120)}
      {field("focus_cap_min", "Daily focus target", 60, 600)}
      <Button variant="primary" onClick={() => api("/day/style", { method: "PUT", json: v }).then(() => api<DayPlan>("/day/plan").then(onSaved))}>Save</Button>
    </div>
  );
}

// Evening follow-up: keep what worked today for tomorrow, one tick each.
function RepeatOffer({ items, onDone }: { items: NonNullable<DayPlan["repeat_offer"]>; onDone: () => void }) {
  const [keep, setKeep] = useState<number[]>(items.map((_, i) => i));
  const [done, setDone] = useState(false);
  if (done) return <p className="mt-4 text-xs text-muted">Added to tomorrow ✓</p>;
  return (
    <div className="rise mt-5 space-y-2 rounded-xl bg-paper/80 p-3">
      <p className="text-sm font-medium">Same again tomorrow?</p>
      <p className="text-xs text-muted">You finished these today. Keep the ones you want at the same time tomorrow.</p>
      <div className="flex flex-wrap gap-2">
        {items.map((it, i) => (
          <label key={i} className={cn("flex cursor-pointer items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs",
            keep.includes(i) ? "border-accent bg-accent/10 text-accent" : "border-line text-muted")}>
            <input type="checkbox" className="sr-only" checked={keep.includes(i)}
              onChange={(e) => setKeep((k) => (e.target.checked ? [...k, i] : k.filter((x) => x !== i)))} />
            {it.label}
          </label>
        ))}
      </div>
      <div className="flex gap-2">
        <Button size="sm" variant="primary" disabled={keep.length === 0}
          onClick={() => api("/day/repeat", { json: { items: items.filter((_, i) => keep.includes(i)) } }).then(() => { setDone(true); onDone(); })}>
          Yes, repeat {keep.length}
        </Button>
        <Button size="sm" variant="ghost" onClick={() => setDone(true)}>Not tomorrow</Button>
      </div>
    </div>
  );
}
