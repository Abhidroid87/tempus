import { Check, MessageCircle, MoreHorizontal, Plus, Scissors } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { Nudge } from "../lib/nudges";
import { WHY_REASONS, isOffer, nudgeBody, nudgeIcon, nudgeTitle } from "../lib/nudges";
import { openTaskPage } from "../lib/router";
import { cn } from "./ui";

// The current suggestion or check-in, styled as a notification (lives in the bell, never over the page):
// icon + short title + one line, ideas as compact rows with one-tap Add, quiet text actions, and the
// rarely-needed answers ("That's wrong", "Don't detect this") behind the … menu.
export function NudgeCard({ version, onChanged, onChat }: { version: number; onChanged: () => void; onChat?: (prefill: string) => void }) {
  const [n, setN] = useState<Nudge | null>(null);
  const [added, setAdded] = useState<number | null>(null);
  const [menu, setMenu] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => { api<{ nudge: Nudge | null }>("/nudges/current").then((r) => setN(r.nudge)).catch(() => undefined); }, [version]);
  useEffect(() => {
    if (!menu) return;
    const close = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setMenu(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [menu]);
  if (!n) return null;
  const answer = (action: string) => api(`/nudges/${n.id}`, { json: { action } }).then(() => { setN(null); onChanged(); });
  const use = (i: number) => api(`/nudges/${n.id}/use`, { json: { index: i } }).then(() => { setAdded(i); setTimeout(() => { setN(null); onChanged(); }, 900); });
  const shrink = () => n.task_id && api("/chat/alternative", { json: { action: "defer", task_id: n.task_id, key: "split", reason: "nudge: shrink it" } })
    .then(() => answer("accepted"));
  const why = (reason: string) => api(`/blocks/${n.block_id ?? 0}/skip`, { json: { reason, task_id: n.task_id } })
    .then(() => { setN(null); onChanged(); });
  const Icon = nudgeIcon(n);
  const offer = isOffer(n);
  return (
    <div ref={box} className="relative rounded-2xl border border-accent/20 bg-accent-soft/60 p-3">
      <div className="flex items-start gap-2.5">
        <span className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-accent text-on-accent"><Icon size={15} /></span>
        <div className="min-w-0 flex-1">
          <p className="text-sm font-semibold leading-tight">{nudgeTitle(n)}</p>
          <p className="mt-0.5 text-xs text-muted">{nudgeBody(n)}</p>
        </div>
        <button onClick={() => setMenu(!menu)} aria-label="More options" className="rounded-full p-1 text-muted hover:bg-paper"><MoreHorizontal size={15} /></button>
      </div>
      {offer && !!n.suggestions?.length && (
        <ul className="mt-2.5 space-y-1">
          {n.suggestions.slice(0, 3).map((s, i) => (
            <li key={i} className="flex items-center gap-2 rounded-xl bg-paper px-2.5 py-1.5">
              <span className="min-w-0 flex-1">
                <span className="block truncate text-[13px] font-medium">{s.title}</span>
                {s.why && <span className="block truncate text-[11px] text-muted">{s.why}</span>}
              </span>
              <span className="shrink-0 rounded-full bg-wash px-2 py-0.5 text-[11px] tabular-nums text-muted">{s.minutes} min</span>
              <button onClick={() => void use(i)} disabled={added !== null} aria-label={`Add ${s.title}`}
                className={cn("grid h-7 w-7 shrink-0 place-items-center rounded-full transition", added === i ? "bg-a-health text-on-accent" : "bg-accent text-on-accent hover:opacity-90")}>
                {added === i ? <Check size={14} /> : <Plus size={14} />}
              </button>
            </li>
          ))}
        </ul>
      )}
      {n.kind === "why" && (
        <div className="mt-2.5 flex flex-wrap gap-1.5 pl-[42px]">
          {WHY_REASONS.map(([k, l]) => (
            <button key={k} onClick={() => void why(k)}
              className="rounded-full border border-line bg-paper px-2.5 py-1 text-[11px] text-ink transition hover:border-accent/50">{l}</button>
          ))}
        </div>
      )}
      <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1 pl-[42px] text-xs">
        {offer && onChat && (
          <button className="flex items-center gap-1 font-medium text-accent hover:underline" onClick={() => {
            void answer("accepted");
            onChat(n.kind === "checkin" ? "Right now I'm " : "Help me plan how to use my free time well.");
          }}><MessageCircle size={12} /> {n.kind === "checkin" ? "Tell Tempus" : "Plan it in chat"}</button>
        )}
        {n.kind === "avoidance" && n.task_id && (
          <button className="flex items-center gap-1 font-medium text-accent hover:underline" onClick={() => void shrink()}><Scissors size={12} /> 10-min starter step</button>
        )}
        {!offer && n.task_id && (
          <button className="font-medium text-accent hover:underline" onClick={() => { void answer("accepted"); openTaskPage(n.task_id!); }}>
            {n.kind === "why" ? "Explain in the task chat" : "Open task"}</button>
        )}
        <button className="text-muted hover:text-ink" onClick={() => void answer("not_now")}>{n.kind === "checkin" ? "I'm on a break" : "Not now"}</button>
      </div>
      {menu && (
        <div className="absolute right-2 top-9 z-10 w-48 rounded-xl border border-line bg-paper p-1 text-xs shadow-lg">
          {!offer && <button className="block w-full rounded-lg px-2 py-1.5 text-left hover:bg-hover" onClick={() => void answer("wrong")}>That's wrong</button>}
          {!offer && <button className="block w-full rounded-lg px-2 py-1.5 text-left hover:bg-hover" onClick={() => void answer("muted")}>Don't detect this again</button>}
          <button className="block w-full rounded-lg px-2 py-1.5 text-left hover:bg-hover" onClick={() => void answer("not_now")}>Dismiss</button>
          {!offer && n.evidence && <p className="border-t border-line px-2 py-1.5 text-muted">Why: {n.evidence}</p>}
        </div>
      )}
    </div>
  );
}
