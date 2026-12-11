import { Bell, BellRing, Check, Lightbulb, PencilLine, Plus, RefreshCw, CalendarClock } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { AiActivity } from "../api";
import { api } from "../api";
import type { Nudge } from "../lib/nudges";
import { nudgeDesktop } from "../lib/nudges";
import { askNotifyPermission, notifyOnce, notifyPermission } from "../lib/notify";
import { go, openTaskPage } from "../lib/router";
import { NudgeCard } from "./NudgeCard";
import { cn } from "./ui";

const KIND = {
  advised: { icon: Lightbulb, tint: "bg-accent text-on-accent", label: "Feedback" },
  created: { icon: Plus, tint: "bg-a-health/15 text-a-health", label: "Added" },
  changed: { icon: RefreshCw, tint: "bg-a-work/15 text-a-work", label: "Changed" },
  learned: { icon: PencilLine, tint: "bg-a-learning/15 text-a-learning", label: "Learned" },
  planned: { icon: CalendarClock, tint: "bg-a-money/15 text-a-money", label: "Planned" },
} as const;

const ago = (iso: string) => {
  const m = Math.round((Date.now() - +new Date(iso)) / 60000);
  if (m < 1) return "now";
  if (m < 60) return `${m}m`;
  if (m < 24 * 60) return `${Math.round(m / 60)}h`;
  return new Date(iso).toLocaleDateString([], { weekday: "short" });
};

// One notification centre: the current suggestion or check-in on top, then feedback, then what Tempus did.
// New items also go to the system's notification area once you allow it (never a pop-up over the page).
export function AiBell({ version, onChanged, onChat }: { version: number; onChanged: () => void; onChat: (prefill: string) => void }) {
  const [acts, setActs] = useState<AiActivity[]>([]);
  const [nudge, setNudge] = useState(false);
  const [open, setOpen] = useState(false);
  const [perm, setPerm] = useState(notifyPermission());
  const [more, setMore] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    api<AiActivity[]>("/ai/activity?limit=20").then((a) => {
      setActs(a);
      a.filter((x) => !x.seen && x.kind === "advised").forEach((x) => notifyOnce(`a${x.id}`, "Feedback from Tempus", x.summary, () => setOpen(true)));
    }).catch(() => undefined);
    api<{ nudge: Nudge | null }>("/nudges/current").then((r) => {
      setNudge(!!r.nudge);
      if (r.nudge) { const d = nudgeDesktop(r.nudge); notifyOnce(`n${r.nudge.id}`, d.title, d.body, () => setOpen(true)); }
    }).catch(() => undefined);
  }, [version, open]);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);
  const unseen = acts.filter((a) => !a.seen).length + (nudge ? 1 : 0);
  const markRead = () => api("/ai/activity/seen", { method: "POST" }).then(() => setActs((a) => a.map((x) => ({ ...x, seen: true }))));
  const feedback = acts.filter((a) => a.kind === "advised").slice(0, 2);
  const rest = acts.filter((a) => !feedback.includes(a));
  return (
    <div className="relative" ref={box}>
      <button aria-label="Notifications" className="relative rounded-full p-2 hover:bg-hover" onClick={() => setOpen(!open)}>
        {unseen ? <BellRing size={16} /> : <Bell size={16} />}
        {unseen > 0 && <span className="absolute -right-0.5 -top-0.5 grid h-4 min-w-4 place-items-center rounded-full bg-accent px-1 text-[10px] font-semibold text-on-accent">{unseen}</span>}
      </button>
      {open && (
        <div className="absolute right-0 z-40 mt-2 w-[24rem] max-w-[calc(100vw-2rem)] rounded-2xl border border-line bg-paper p-3 shadow-2xl">
          <div className="mb-2 flex items-center gap-2 px-1">
            <p className="text-base font-semibold">Notifications</p>
            {acts.some((a) => !a.seen) && (
              <button onClick={() => void markRead()} className="ml-auto flex items-center gap-1 text-xs text-muted hover:text-ink"><Check size={12} /> Mark all read</button>
            )}
          </div>
          {perm === "default" && (
            <button className="mb-3 flex w-full items-center gap-2 rounded-2xl border border-dashed border-accent/40 px-3 py-2 text-left text-xs text-accent hover:bg-accent-soft/50"
              onClick={() => void askNotifyPermission().then(setPerm)}>
              <BellRing size={14} /> Show these in your system notifications too
            </button>
          )}
          {nudge && (
            <Section title="Now">
              <NudgeCard version={version} onChanged={() => { setNudge(false); onChanged(); }} onChat={(t) => { setOpen(false); onChat(t); }} />
            </Section>
          )}
          {feedback.length > 0 && <Section title="Feedback">{feedback.map((a) => <Row key={a.id} a={a} />)}</Section>}
          <Section title="Earlier">
            {rest.length === 0 && !nudge && !feedback.length && <p className="px-2 py-4 text-center text-sm text-muted">You're all caught up.</p>}
            {(more ? rest.slice(0, 12) : rest.slice(0, 4)).map((a) => <Row key={a.id} a={a} />)}
            {rest.length > 4 && (
              <button onClick={() => setMore(!more)} className="w-full rounded-xl px-2 py-1 text-left text-xs text-muted hover:text-ink">
                {more ? "Show less" : `Show ${Math.min(12, rest.length) - 4} more`}
              </button>
            )}
          </Section>
          <button className="mt-1 w-full rounded-xl px-2 py-1.5 text-center text-xs text-accent hover:bg-hover" onClick={() => { setOpen(false); go("memory"); }}>
            Everything Tempus knows about you →
          </button>
        </div>
      )}
    </div>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="mb-2">
      <p className="px-1 pb-1 text-[11px] font-medium uppercase tracking-wide text-muted">{title}</p>
      <div className="space-y-0.5">{children}</div>
    </section>
  );
}

function Row({ a }: { a: AiActivity }) {
  const k = KIND[a.kind as keyof typeof KIND] ?? KIND.changed;
  const Icon = k.icon;
  return (
    <button disabled={!a.task_id} onClick={() => a.task_id && openTaskPage(a.task_id)}
      className={cn("flex w-full items-start gap-2.5 rounded-2xl px-2 py-2 text-left enabled:hover:bg-hover", a.kind === "advised" && "bg-accent-soft/50")}>
      <span className={cn("grid h-7 w-7 shrink-0 place-items-center rounded-full", k.tint)}><Icon size={13} /></span>
      <span className="min-w-0 flex-1">
        <span className="block text-[11px] text-muted">{k.label} · {ago(a.created_at)}</span>
        <span className="line-clamp-3 block text-[13px] leading-snug">{a.summary}</span>
      </span>
      {!a.seen && <span className="mt-1.5 h-2 w-2 shrink-0 rounded-full bg-accent" aria-label="unread" />}
    </button>
  );
}
