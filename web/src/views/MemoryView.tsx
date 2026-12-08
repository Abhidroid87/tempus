import { Bell, Brain, UserRound } from "lucide-react";
import { useEffect, useState } from "react";
import type { AiActivity } from "../api";
import { api } from "../api";
import { openTaskPage } from "../lib/router";
import { Card, ErrorText } from "../components/ui";

interface Memory {
  profile: { identity?: string; aspirations?: { title: string; why: string }[]; peak_hours?: string; low_hours?: string;
    availability_text?: string; pitfalls?: string[]; work_style?: string; preferred_block_min?: number };
  tasks: { id: number; title: string; context: Record<string, string> }[];
}

// Everything the AI keeps about you, in one place, plus a record of what it did on its own.
// Per-task facts are edited/forgotten on each task's page ("What Tempus knows").
export function MemoryView({ version, onProfile }: { version: number; onProfile: () => void }) {
  const [m, setM] = useState<Memory | null>(null);
  const [acts, setActs] = useState<AiActivity[]>([]);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api<Memory>("/ai/memory").then(setM).catch((e) => setError(e.message));
    api<AiActivity[]>("/ai/activity?limit=100").then(setActs).catch(() => undefined);
  }, [version]);
  const p = m?.profile ?? {};
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <ErrorText error={error} />
      <div className="space-y-5">
        <Card className="space-y-2 p-5 text-sm">
          <div className="flex items-center gap-2">
            <UserRound size={16} className="text-muted" /><h2 className="font-medium">About you</h2>
            <button onClick={onProfile} className="ml-auto text-xs text-accent hover:underline">Redo the interview</button>
          </div>
          {!p.identity && <p className="text-muted">No profile yet. Open Chat → Profile to start.</p>}
          {p.identity && <p>{p.identity}</p>}
          {p.aspirations?.map((a) => <p key={a.title}>• <b>{a.title}</b>: {a.why}</p>)}
          {p.identity && (
            <p className="text-muted">
              {p.work_style?.replace("_", " ")} · ~{p.preferred_block_min} min sessions · sharpest {p.peak_hours || "?"} · low {p.low_hours || "?"} · free {p.availability_text || "?"}
            </p>
          )}
          {!!p.pitfalls?.length && <p className="text-muted">Watch out for: {p.pitfalls.join(", ")}</p>}
        </Card>
        <Card className="space-y-3 p-5 text-sm">
          <div className="flex items-center gap-2"><Brain size={16} className="text-muted" /><h2 className="font-medium">What it learned per task</h2></div>
          {m && m.tasks.length === 0 && <p className="text-muted">Nothing yet. Talk about a task on its page and it keeps what matters.</p>}
          {m?.tasks.map((t) => (
            <button key={t.id} onClick={() => openTaskPage(t.id)} className="block w-full rounded-aw border border-line p-3 text-left hover:bg-hover">
              <p className="font-medium">{t.title}</p>
              {Object.entries(t.context).map(([k, v]) => <p key={k} className="text-xs"><span className="text-muted">{k.replace(/_/g, " ")}:</span> {v}</p>)}
            </button>
          ))}
        </Card>
      </div>
      <Card className="space-y-1 p-5 text-sm">
        <div className="mb-2 flex items-center gap-2"><Bell size={16} className="text-muted" /><h2 className="font-medium">What it did</h2></div>
        {acts.length === 0 && <p className="text-muted">Nothing yet.</p>}
        {acts.map((a) => <ActivityRow key={a.id} a={a} />)}
      </Card>
    </div>
  );
}

export function ActivityRow({ a }: { a: AiActivity }) {
  const icon = { created: "＋", changed: "↻", learned: "✎", planned: "◷", advised: "!" }[a.kind] ?? "•";
  return (
    <button disabled={!a.task_id} onClick={() => a.task_id && openTaskPage(a.task_id)}
      className="flex w-full items-start gap-2 rounded-aw px-2 py-1.5 text-left enabled:hover:bg-hover">
      <span className="w-4 shrink-0 text-muted">{icon}</span>
      <span className="flex-1">{a.summary}</span>
      <span className="shrink-0 text-xs text-muted">{new Date(a.created_at).toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" })}</span>
    </button>
  );
}
