import { Bell, Brain, Pencil, UserRound } from "lucide-react";
import { useEffect, useState } from "react";
import type { AiActivity, Profile, ProfileDoc } from "../api";
import { api } from "../api";
import { openTaskPage } from "../lib/router";
import { Interview } from "../components/ChatDrawer";
import { Button, Card, ErrorText, Textarea } from "../components/ui";

interface Memory {
  profile: { identity?: string; aspirations?: { title: string; why: string }[]; peak_hours?: string; low_hours?: string;
    availability_text?: string; pitfalls?: string[]; work_style?: string; preferred_block_min?: number };
  tasks: { id: number; title: string; context: Record<string, string> }[];
}

// Your profile and everything the AI keeps about you: the About me document (the assistant adds what it
// learns in chats; you can edit it), the one-time interview, per-task facts and what it did on its own.
export function MemoryView({ version, startInterview = false, onInterviewDone }: {
  version: number; startInterview?: boolean; onInterviewDone?: () => void;
}) {
  const [m, setM] = useState<Memory | null>(null);
  const [acts, setActs] = useState<AiActivity[]>([]);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api<Memory>("/ai/memory").then(setM).catch((e) => setError(e.message));
    api<AiActivity[]>("/ai/activity?limit=100").then(setActs).catch(() => undefined);
  }, [version]);
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <ErrorText error={error} />
      <div className="space-y-5">
        <AboutMe version={version} startInterview={startInterview} onInterviewDone={onInterviewDone} />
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
      className={`flex w-full items-start gap-2 rounded-aw px-2 py-1.5 text-left enabled:hover:bg-hover ${a.kind === "advised" ? "bg-accent-soft" : ""}`}>
      <span className="w-4 shrink-0 text-muted">{icon}</span>
      <span className="flex-1">{a.summary}</span>
      <span className="shrink-0 text-xs text-muted">{new Date(a.created_at).toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" })}</span>
    </button>
  );
}

// The About me document: rendered by section; Edit opens the Markdown as you'd write it in Obsidian.
function AboutMe({ version, startInterview, onInterviewDone }: { version: number; startInterview: boolean; onInterviewDone?: () => void }) {
  const [d, setD] = useState<ProfileDoc | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [interview, setInterview] = useState<Profile | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = () => api<ProfileDoc>("/profile/doc").then(setD).catch((e) => setError(e.message));
  useEffect(() => { void load(); }, [version]);
  const openInterview = () => api<Profile>("/profile").then(setInterview).catch((e) => setError(e.message));
  useEffect(() => { if (startInterview) void openInterview(); }, [startInterview]);
  const save = async () => {
    try { setD(await api<ProfileDoc>("/profile/doc", { method: "PUT", json: { doc: editing ?? "" } })); setEditing(null); }
    catch (e) { setError((e as Error).message); }
  };
  const sections = parse(d?.doc ?? "");
  if (interview) {
    return (
      <Card className="p-0">
        <Interview profile={interview}
          onDone={() => { setInterview(null); void load(); onInterviewDone?.(); }}
          onSkip={() => { void api("/profile/interview/skip", { method: "POST" }); setInterview(null); onInterviewDone?.(); }} />
      </Card>
    );
  }
  return (
    <Card className="space-y-3 p-5 text-sm">
      <div className="flex items-center gap-2">
        <UserRound size={16} className="text-muted" /><h2 className="font-medium">About me</h2>
        <span className="text-xs text-muted">the assistant reads this before every answer, and adds what it learns</span>
        <div className="ml-auto flex gap-1">
          {editing === null && <Button size="sm" variant="ghost" onClick={() => setEditing(d?.doc || "# About me\n\n" + (d?.sections ?? []).map((x) => `## ${x}\n`).join("\n"))}><Pencil size={13} /> Edit</Button>}
          <Button size="sm" variant="ghost" onClick={() => void openInterview()}>{d?.interview_done ? "Redo the interview" : "Answer a few questions"}</Button>
        </div>
      </div>
      <ErrorText error={error} />
      {editing !== null ? (
        <div className="space-y-2">
          <Textarea value={editing} onChange={(e) => setEditing(e.target.value)} className="min-h-80 font-mono text-xs" />
          <div className="flex gap-2"><Button variant="primary" size="sm" onClick={() => void save()}>Save</Button>
            <Button variant="ghost" size="sm" onClick={() => setEditing(null)}>Cancel</Button></div>
        </div>
      ) : sections.length === 0 ? (
        <p className="text-muted">Nothing yet. Answer a few questions, or just chat: it notes your interests, goals and preferences as you go.</p>
      ) : sections.map(([h, lines]) => (
        <div key={h}>
          <p className="text-xs font-medium uppercase tracking-wide text-muted">{h}</p>
          {lines.map((l, i) => <p key={i}>{l.replace(/^- /, "• ")}</p>)}
        </div>
      ))}
    </Card>
  );
}

function parse(doc: string): [string, string[]][] {
  const out: [string, string[]][] = [];
  for (const line of doc.split("\n")) {
    if (line.startsWith("## ")) out.push([line.slice(3).trim(), []]);
    else if (line.trim() && !line.startsWith("# ") && out.length) out[out.length - 1][1].push(line.trim());
  }
  return out.filter(([, l]) => l.length);
}
