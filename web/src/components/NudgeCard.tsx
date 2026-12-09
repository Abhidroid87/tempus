import { Compass, Footprints, Lightbulb, MessageCircle, Scissors, Sparkles, Timer } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../api";
import { openTaskPage } from "../lib/router";
import { Button } from "./ui";

interface Idea { title: string; minutes: number; why?: string; source?: string }
interface Nudge {
  id: number; kind: "avoidance" | "drift" | "freetime" | "coach" | "checkin"; task_id: number | null; message: string; evidence: string; suggestions?: Idea[];
  gap_start?: string | null; gap_end?: string | null;
}

// The detectors (avoidance, mid-block drift / frequent pausing) and the coach (free time, momentum, an open
// day, "what are you doing now?") speak here, at most once every 45 minutes. A tinted card, never a modal;
// every nudge can be waved off or corrected.
export function NudgeCard({ version, onChanged, onChat }: { version: number; onChanged: () => void; onChat?: (prefill: string) => void }) {
  const [n, setN] = useState<Nudge | null>(null);
  useEffect(() => { api<{ nudge: Nudge | null }>("/nudges/current").then((r) => setN(r.nudge)).catch(() => undefined); }, [version]);
  if (!n) return null;
  const answer = (action: string) => api(`/nudges/${n.id}`, { json: { action } }).then(() => setN(null));
  const shrink = () => n.task_id && api("/chat/alternative", { json: { action: "defer", task_id: n.task_id, key: "split", reason: "nudge: shrink it" } })
    .then(() => answer("accepted")).then(onChanged);
  const offers = n.kind === "freetime" || n.kind === "coach" || n.kind === "checkin"; // ways to use your time
  const Icon = { avoidance: Lightbulb, freetime: Sparkles, coach: Compass, checkin: Timer, drift: Footprints }[n.kind];
  const use = (i: number) => api(`/nudges/${n.id}/use`, { json: { index: i } }).then(() => setN(null)).then(onChanged);
  return (
    <section className="rise ai-aura flex flex-wrap items-start gap-3 rounded-2xl border border-accent/20 bg-accent/5 p-4">
      <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-accent/15 text-accent"><Icon size={17} /></span>
      <div className="min-w-0 flex-1 space-y-2">
        <p className="text-sm">{n.message}</p>
        {n.evidence && <p className="text-xs text-muted">Noticed: {n.evidence}</p>}
        {offers && (
          <div className="grid gap-2 sm:grid-cols-3">
            {(n.suggestions ?? []).map((s, i) => (
              <button key={i} onClick={() => use(i)}
                className="rounded-xl border border-line bg-paper p-2.5 text-left text-sm transition hover:-translate-y-0.5 hover:border-accent/50 hover:shadow-sm">
                <span className="block font-medium">{s.title}</span>
                <span className="block text-xs text-muted">{s.minutes} min{s.why ? ` · ${s.why}` : ""}</span>
              </button>
            ))}
          </div>
        )}
        <div className="flex flex-wrap gap-2">
          {n.kind === "avoidance" && n.task_id && <Button size="sm" variant="primary" onClick={shrink}><Scissors size={13} /> 10-min starter step</Button>}
          {offers && onChat && (
            <Button size="sm" variant="soft" onClick={() => {
              void answer("accepted");
              onChat(n.kind === "checkin" ? "Right now I'm " : `I'm free${n.gap_end ? ` until ${new Date(n.gap_end).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}` : ""}. Help me plan how to use this time well.`);
            }}><MessageCircle size={13} /> {n.kind === "checkin" ? "Tell Tempus" : "Let's plan it together"}</Button>
          )}
          {n.task_id && !offers && <Button size="sm" variant="soft" onClick={() => { void answer("accepted"); openTaskPage(n.task_id!); }}><MessageCircle size={13} /> Talk it through</Button>}
          <Button size="sm" variant="ghost" onClick={() => answer("not_now")}>{n.kind === "checkin" ? "I'm on a break" : "Not now"}</Button>
          {!offers && <Button size="sm" variant="ghost" onClick={() => answer("wrong")}>That's wrong</Button>}
          {!offers && <Button size="sm" variant="ghost" className="text-muted" onClick={() => answer("muted")}>Don't detect this</Button>}
        </div>
      </div>
    </section>
  );
}
