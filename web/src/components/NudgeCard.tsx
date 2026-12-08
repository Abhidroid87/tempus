import { Footprints, Lightbulb, MessageCircle, Scissors } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../api";
import { openTaskPage } from "../lib/router";
import { Button } from "./ui";

interface Nudge { id: number; kind: "avoidance" | "drift"; task_id: number | null; message: string; evidence: string }

// The two detectors (avoidance, mid-block drift / frequent pausing) speak here, at most once every 45
// minutes. A tinted card, never a modal; every nudge can be waved off or corrected.
export function NudgeCard({ version, onChanged }: { version: number; onChanged: () => void }) {
  const [n, setN] = useState<Nudge | null>(null);
  useEffect(() => { api<{ nudge: Nudge | null }>("/nudges/current").then((r) => setN(r.nudge)).catch(() => undefined); }, [version]);
  if (!n) return null;
  const answer = (action: string) => api(`/nudges/${n.id}`, { json: { action } }).then(() => setN(null));
  const shrink = () => n.task_id && api("/chat/alternative", { json: { action: "defer", task_id: n.task_id, key: "split", reason: "nudge: shrink it" } })
    .then(() => answer("accepted")).then(onChanged);
  const Icon = n.kind === "avoidance" ? Lightbulb : Footprints;
  return (
    <section className="rise ai-aura flex flex-wrap items-start gap-3 rounded-2xl border border-accent/20 bg-accent/5 p-4">
      <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-accent/15 text-accent"><Icon size={17} /></span>
      <div className="min-w-0 flex-1 space-y-2">
        <p className="text-sm">{n.message}</p>
        <p className="text-xs text-muted">Noticed: {n.evidence}</p>
        <div className="flex flex-wrap gap-2">
          {n.kind === "avoidance" && n.task_id && <Button size="sm" variant="primary" onClick={shrink}><Scissors size={13} /> 10-min starter step</Button>}
          {n.task_id && <Button size="sm" variant="soft" onClick={() => { void answer("accepted"); openTaskPage(n.task_id!); }}><MessageCircle size={13} /> Talk it through</Button>}
          <Button size="sm" variant="ghost" onClick={() => answer("not_now")}>Not now</Button>
          <Button size="sm" variant="ghost" onClick={() => answer("wrong")}>That's wrong</Button>
          <Button size="sm" variant="ghost" className="text-muted" onClick={() => answer("muted")}>Don't detect this</Button>
        </div>
      </div>
    </section>
  );
}
