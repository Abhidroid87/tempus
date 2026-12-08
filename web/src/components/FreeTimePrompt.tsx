import { Sparkles, X } from "lucide-react";
import { useEffect, useState } from "react";
import type { Verification } from "../api";
import { api, hm, mins } from "../api";
import { VerificationPanel } from "./TaskForm";
import { Button } from "./ui";

// "You're free 19:00–20:00 — want to use it?" Pops up for the next unplanned gap inside your
// available hours (from your profile), with uses drawn from your journals, backlog and aspirations.
// Accepting still goes through the PC check; "Keep it free" is a real answer and is remembered.
interface Suggestion { title: string; minutes: number; why: string; source: "journal" | "backlog" | "profile"; task_id?: number; goal_slug?: string }
interface Gap { start_at: string; end_at: string; minutes: number; suggestions: Suggestion[] }
const KEY = "tempus.freeTimeAnswered";
const SNOOZE = "tempus.freeTimeSnoozeUntil";
const SOURCE = { journal: "from your journal", backlog: "from your backlog", profile: "from your profile" };

export function FreeTimePrompt({ onChanged, onChat }: { onChanged: () => void; onChat: (text: string) => void }) {
  const [gap, setGap] = useState<Gap | null>(null);
  const [picked, setPicked] = useState<Suggestion | null>(null);
  const [v, setV] = useState<Verification | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const check = () => {
      if (document.visibilityState !== "visible" || Date.now() < Number(localStorage.getItem(SNOOZE) ?? 0)) return;
      api<Gap[]>("/suggestions/free-time").then((gs) => {
        const answered: string[] = JSON.parse(localStorage.getItem(KEY) ?? "[]");
        const soon = gs.find((g) => !answered.includes(g.start_at) && new Date(g.start_at).getTime() - Date.now() < 3 * 3600e3);
        setGap(soon ?? null);
      }).catch(() => undefined);
    };
    check();
    const id = setInterval(check, 10 * 60_000); // gentle: at most every 10 minutes
    return () => clearInterval(id);
  }, []);

  if (!gap) return null;
  const answer = () => {
    const answered: string[] = JSON.parse(localStorage.getItem(KEY) ?? "[]");
    localStorage.setItem(KEY, JSON.stringify([...answered.slice(-50), gap.start_at]));
    setGap(null); setPicked(null); setV(null);
  };
  const body = (s: Suggestion) => s.task_id
    ? { task_id: s.task_id, patch: { not_before: gap.start_at }, ai: false }
    : { draft: { title: s.title, estimate_min: Math.max(15, Math.min(s.minutes, gap.minutes)), tier: 3, not_before: gap.start_at,
        goal_slug: s.goal_slug ?? null, why: s.why }, ai: false };

  return (
    <div role="dialog" aria-label="Free time" className="fixed bottom-4 right-4 z-30 w-[92vw] max-w-sm rounded-aw border border-accent/40 bg-paper p-4 shadow-2xl">
      <div className="flex items-start justify-between gap-2">
        <p className="flex items-center gap-1.5 font-display"><Sparkles size={16} className="text-accent" /> You're free {hm(gap.start_at)}–{hm(gap.end_at)}</p>
        <button aria-label="Ask me in 30 minutes" title="Ask me in 30 minutes" onClick={() => { localStorage.setItem(SNOOZE, String(Date.now() + 30 * 60_000)); setGap(null); }} className="text-muted hover:text-ink"><X size={16} /></button>
      </div>
      <p className="mb-2 text-xs text-muted">{mins(gap.minutes)} with nothing planned. Want to use it?</p>
      {!picked && (
        <ul className="space-y-1.5">
          {gap.suggestions.map((s) => (
            <li key={s.title}>
              <button className="w-full rounded-aw border border-line p-2 text-left text-sm hover:border-accent" onClick={() => {
                setPicked(s); setError(null);
                api<Verification>("/verify/task", { json: body(s) }).then(setV).catch((e) => setError(e.message));
              }}>
                <span className="block">{s.title}</span>
                <span className="text-[11px] text-muted">{mins(Math.min(s.minutes, gap.minutes))} · {SOURCE[s.source]}</span>
              </button>
            </li>
          ))}
          {gap.suggestions.length === 0 && <li className="text-sm text-muted">Nothing in your backlog or journals yet. Tell me what you'd like to do.</li>}
        </ul>
      )}
      {picked && (
        <div className="space-y-2">
          <p className="text-sm"><b>{picked.title}</b></p>
          {v ? <VerificationPanel v={v} /> : !error && <p className="text-xs text-muted">Checking with the PC model…</p>}
          {error && <p className="text-xs text-tier1">{error}</p>}
          <div className="flex gap-2">
            <Button onClick={() => { setPicked(null); setV(null); }}>Back</Button>
            <Button variant="primary" disabled={!v?.lockable} onClick={() => {
              const s = picked;
              const go = s.task_id ? api(`/tasks/${s.task_id}`, { method: "PATCH", json: { not_before: gap.start_at } }) : api("/tasks", { json: (body(s) as { draft: object }).draft });
              go.then(() => { answer(); onChanged(); }).catch((e) => setError(e.message));
            }}>Lock it in</Button>
          </div>
        </div>
      )}
      {!picked && (
        <div className="mt-3 flex gap-2">
          <Button variant="ghost" onClick={answer}>Keep it free</Button>
          <Button variant="ghost" onClick={() => { onChat(`I'm free ${hm(gap.start_at)}-${hm(gap.end_at)} today. I'd like to `); setGap(null); }}>Something else…</Button>
        </div>
      )}
    </div>
  );
}
