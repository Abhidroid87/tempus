import { ArrowLeft, Brain, CalendarClock, Check, Loader2, Pencil, Plus, Send, Sparkles, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { TaskChatReply, TaskDetail } from "../api";
import { api, hm } from "../api";
import { Badge, Button, Card, ErrorText, Input, Textarea, TierBadge, cn } from "../components/ui";
import { TaskOptions } from "../components/TaskOptions";
import { ChangeSetCard } from "../components/ChangeSetCard";
import { MicButton } from "../components/MicButton";
import { MoveCard } from "../components/MoveCard";
import { PriorityPicker, ReminderPicker, WhenPicker } from "../components/TimeControls";
import { AreaPicker } from "../components/AreaPicker";
import { Burst } from "../components/Burst";
import { Cover } from "../components/Cover";
import { areaColor } from "../lib/areas";

// A task as its own page (Linear-style): the work on the left (why, big notes, subtasks), the
// facts on the right (properties, what Tempus knows), and a conversation with the AI about THIS
// task that can refine it: ask for context, break it down, move it, or offer options when you're stuck.
export function TaskPage({ taskId, onEdit, onChanged, onBack }: {
  taskId: number; onEdit: (id: number) => void; onChanged: () => void; onBack: () => void;
}) {
  const [t, setT] = useState<TaskDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = () => api<TaskDetail>(`/tasks/${taskId}/detail`).then(setT).catch((e) => setError(e.message));
  useEffect(() => { void load(); }, [taskId]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!t) return <div className="p-6"><ErrorText error={error} />{!error && <Loader2 className="animate-spin text-muted" />}</div>;
  const patch = (body: Record<string, unknown>) =>
    api<{ task: unknown }>(`/tasks/${t.id}`, { method: "PATCH", json: body }).then(() => { void load(); onChanged(); });

  return (
    <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_380px]">
      <div className="min-w-0 space-y-5">
        <div className="flex items-center gap-2">
          <button onClick={onBack} className="rounded p-1 text-muted hover:bg-hover" aria-label="Back"><ArrowLeft size={18} /></button>
          <TierBadge tier={t.tier} />
          {t.fixed && <Badge className="bg-accent/15 text-accent">📌 fixed {t.not_before ? hm(t.not_before) : ""}</Badge>}
          {t.importance >= 4 && <Badge className={t.importance >= 5 ? "bg-tier1/15 text-tier1" : "bg-accent/15 text-accent"}>{t.importance >= 5 ? "must happen" : "high priority"}</Badge>}
          <Badge>{t.status}</Badge>
          {t.goal && <Badge className="bg-goal/15 text-goal">{t.goal.title}</Badge>}
          <Button variant="ghost" className="ml-auto" onClick={() => onEdit(t.id)}><Pencil size={14} /> Edit schedule</Button>
        </div>
        <div className="relative">
          <Cover title={t.title} area={t.area} className="h-32" />
          <h1 className="absolute bottom-3 left-4 right-4 font-display text-2xl leading-tight drop-shadow-sm">{t.title}</h1>
        </div>
        <AreaPicker area={t.area} onChange={(area) => patch({ area })} />
        <WhyField value={t.why} onSave={(why) => patch({ why })} />
        <Subtasks t={t} onSave={(checklist) => patch({ checklist })} />
        <Notes t={t} onSave={(notes) => patch({ notes })} />
      </div>

      <aside className="space-y-4">
        <Card className="space-y-2 p-4 text-sm">
          <p className="text-xs font-medium uppercase tracking-wide text-muted">Details</p>
          <Row label="Time">{t.remaining_min} of {t.estimate_min} min left</Row>
          <Row label="Deadline">{t.deadline ? new Date(t.deadline).toLocaleString([], { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "none"}</Row>
          <Row label="When">{t.time_windows_text}</Row>
          <Row label="Energy">{t.cognitive_demand === "fresh_mind" ? "fresh mind" : "any time"}</Row>
          <div className="space-y-2 border-t border-line pt-3">
            <WhenPicker startAt={t.fixed || t.not_before ? t.not_before : null} fixed={!!t.fixed}
              onChange={(v) => patch({ not_before: v.start_at ? new Date(v.start_at).toISOString() : null, fixed: !!v.start_at && v.fixed,
                ...(v.fixed && t.remind_min == null ? { remind_min: 10 } : {}) })} />
            <PriorityPicker value={Math.max(3, Math.min(5, t.importance))} onChange={(importance) => patch({ importance })} />
            <ReminderPicker minutes={t.remind_min} alarm={!!t.alarm} onChange={(v) => patch(v)} />
          </div>
          {t.upcoming.length > 0 && (
            <div className="pt-1">
              <p className="mb-1 flex items-center gap-1 text-xs text-muted"><CalendarClock size={12} /> Next blocks</p>
              {t.upcoming.map((b) => <p key={b.id} className="text-xs">{new Date(b.start_at).toLocaleDateString([], { weekday: "short" })} {hm(b.start_at)}–{hm(b.end_at)}</p>)}
            </div>
          )}
          {t.evidence.length > 0 && <div className="flex flex-wrap gap-1 pt-1">{t.evidence.map((e) => <Badge key={e}>{e}</Badge>)}</div>}
        </Card>
        {t.status !== "done" && <MoveCard taskId={t.id} onMoved={() => { void load(); onChanged(); }} />}
        <Knows t={t} onSave={(context) => patch({ context })} />
        <TaskChat t={t} onReply={(r) => setT(r.task)} onChanged={() => { void load(); onChanged(); }} />
      </aside>
    </div>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return <div className="flex gap-3"><span className="w-20 shrink-0 text-muted">{label}</span><span>{children}</span></div>;
}

function WhyField({ value, onSave }: { value: string; onSave: (v: string) => void }) {
  const [v, setV] = useState(value);
  useEffect(() => setV(value), [value]);
  return (
    <Input className="border-transparent bg-transparent px-0 text-muted hover:border-line focus:border-accent" placeholder="Why does this matter?"
      value={v} onChange={(e) => setV(e.target.value)} onBlur={() => v !== value && onSave(v)} />
  );
}

function Subtasks({ t, onSave }: { t: TaskDetail; onSave: (c: TaskDetail["checklist"]) => void }) {
  const [add, setAdd] = useState("");
  const [popped, setPopped] = useState<string | null>(null);
  const [burst, setBurst] = useState(0);
  const items = t.checklist ?? [];
  const done = items.filter((c) => c.done).length;
  return (
    <section>
      <div className="mb-2 flex items-center gap-2">
        <h2 className="text-sm font-medium">Subtasks</h2>
        {items.length > 0 && <span className="text-xs text-muted">{done}/{items.length}</span>}
        {items.length > 0 && <div className="h-1 flex-1 overflow-hidden rounded bg-line"><div className="h-full bg-accent" style={{ width: `${(done / items.length) * 100}%` }} /></div>}
      </div>
      <ul className="relative space-y-1">
        <Burst trigger={burst} color={areaColor(t.area)} />
        {items.map((c) => (
          <li key={c.id} className="group flex items-center gap-2 rounded-aw px-1 py-1 hover:bg-hover">
            <button onClick={() => {
              const next = items.map((x) => (x.id === c.id ? { ...x, done: !x.done } : x));
              if (!c.done) { setPopped(c.id); if (next.every((x) => x.done)) setBurst((n) => n + 1); }
              onSave(next);
            }}
              className={cn("relative flex h-4 w-4 items-center justify-center rounded-full border transition-colors", c.id === popped && c.done && "tick-pop")}
              style={c.done ? { background: areaColor(t.area), borderColor: areaColor(t.area), color: "white" } : { borderColor: "var(--color-muted)" }}>
              {c.done && <Check size={10} />}
            </button>
            <span className={cn("flex-1 text-sm", c.done && "text-muted line-through")}>{c.title}</span>
            <button className="invisible text-muted group-hover:visible" aria-label="Remove" onClick={() => onSave(items.filter((x) => x.id !== c.id))}><X size={14} /></button>
          </li>
        ))}
      </ul>
      <form className="mt-1 flex items-center gap-2" onSubmit={(e) => {
        e.preventDefault();
        if (add.trim()) { onSave([...items, { id: Math.random().toString(36).slice(2, 10), title: add.trim(), done: false }]); setAdd(""); }
      }}>
        <Plus size={14} className="text-muted" />
        <Input className="border-transparent bg-transparent px-0 hover:border-line" placeholder="Add a subtask" value={add} onChange={(e) => setAdd(e.target.value)} />
      </form>
    </section>
  );
}

function Notes({ t, onSave }: { t: TaskDetail; onSave: (n: string) => void }) {
  const [v, setV] = useState(t.notes);
  const [saved, setSaved] = useState(false);
  useEffect(() => setV(t.notes), [t.id, t.notes]);
  return (
    <section>
      <h2 className="mb-2 flex items-center gap-2 text-sm font-medium">Notes {saved && <span className="text-xs font-normal text-muted">saved</span>}</h2>
      <Textarea className="min-h-[320px] font-[inherit] leading-relaxed" placeholder="Everything about this task: plan, links, what you tried, what's left. Tempus reads it when it helps you."
        value={v} onChange={(e) => { setV(e.target.value); setSaved(false); }}
        onBlur={() => { if (v !== t.notes) { onSave(v); setSaved(true); } }} />
    </section>
  );
}

// What the AI learned about this task in conversation; every item is yours to correct or forget.
function Knows({ t, onSave }: { t: TaskDetail; onSave: (c: Record<string, string>) => void }) {
  const entries = Object.entries(t.context ?? {});
  return (
    <Card className="space-y-2 p-4 text-sm">
      <p className="flex items-center gap-1.5 text-xs font-medium uppercase tracking-wide text-muted"><Brain size={12} /> What Tempus knows</p>
      {entries.length === 0 && <p className="text-xs text-muted">Nothing yet. Tell it in the chat below what "done" means, what you need, or what's blocking you.</p>}
      {entries.map(([k, v]) => (
        <div key={k} className="group flex items-start gap-2">
          <span className="w-24 shrink-0 text-muted">{k.replace(/_/g, " ")}</span>
          <span className="flex-1">{v}</span>
          <button className="invisible text-muted group-hover:visible" title="Forget this" onClick={() => {
            const next = { ...t.context }; delete next[k]; onSave(next);
          }}><X size={14} /></button>
        </div>
      ))}
    </Card>
  );
}

function TaskChat({ t, onReply, onChanged }: { t: TaskDetail; onReply: (r: TaskChatReply) => void; onChanged: () => void }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { void end.current?.scrollIntoView({ block: "nearest" }); }, [t.comments.length, busy]);
  const send = async () => {
    const body = text.trim();
    if (!body) return;
    setBusy(true); setError(null); setText("");
    try { onReply(await api<TaskChatReply>(`/tasks/${t.id}/chat`, { json: { body } })); }
    catch (e) { setError((e as Error).message); setText(body); }
    finally { setBusy(false); }
  };
  return (
    <Card className="flex max-h-[70vh] flex-col p-0">
      <p className="flex items-center gap-1.5 border-b border-line px-4 py-2.5 text-xs font-medium uppercase tracking-wide text-muted">
        <Sparkles size={12} /> Talk about this task only
      </p>
      <div className="flex-1 space-y-2 overflow-y-auto p-3">
        {t.comments.length === 0 && (
          <div className="space-y-1.5 text-xs text-muted">
            <p>Ask anything about this task. Try:</p>
            {["Break it down for me", "I don't think I can finish this today", "Done means it's live on my domain"].map((s) => (
              <button key={s} onClick={() => setText(s)} className="block rounded-full border border-line px-2.5 py-1 hover:bg-hover">{s}</button>
            ))}
          </div>
        )}
        {t.comments.map((c) => (
          <div key={c.id} className={cn("max-w-[90%] rounded-lg px-3 py-2 text-sm", c.source === "ai" ? "bg-wash" : "ml-auto bg-ink text-paper")}>
            <p className="whitespace-pre-wrap">{c.body}</p>
            {c.source === "ai" && c.change_set && <ChangeSetCard taskId={t.id} commentId={c.id} cs={c.change_set} area={t.area} onApplied={onChanged} />}
            {c.source === "ai" && c.options && c.options.length > 0 && <TaskOptions taskId={t.id} commentId={c.id} options={c.options} onApplied={onChanged} />}
            <p className={cn("mt-0.5 text-[10px]", c.source === "ai" ? "text-muted" : "text-paper/60")}>
              {c.source === "mobile" ? "from phone · " : ""}{hm(c.created_at)}{c.intent && c.intent !== "note" && c.source !== "ai" ? ` · ${c.intent.replace("_", " ")}` : ""}
            </p>
          </div>
        ))}
        {busy && <div className="ai-aura rounded-lg px-3 py-2 text-xs text-muted">Thinking about “{t.title}”…</div>}
        <ErrorText error={error} />
        <div ref={end} />
      </div>
      <form className="flex gap-2 border-t border-line p-2.5" onSubmit={(e) => { e.preventDefault(); void send(); }}>
        <MicButton onText={setText} />
        <Input value={text} onChange={(e) => setText(e.target.value)} placeholder="Message about this task…" disabled={busy} />
        <Button variant="primary" disabled={busy || !text.trim()} aria-label="Send"><Send size={14} /></Button>
      </form>
    </Card>
  );
}
