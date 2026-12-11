import {
  ArrowLeft, Brain, CalendarClock, Check, Loader2, NotebookPen,
  Pencil, Play, Plus, Sparkles, Target, X,
} from "lucide-react";
import { useEffect, useState } from "react";
import type { ChatSessionInfo, TaskDetail } from "../api";
import { api, hm, mins } from "../api";
import { AreaPicker } from "../components/AreaPicker";
import { AssistantChat } from "../components/AssistantChat";
import { Burst } from "../components/Burst";
import { Cover } from "../components/Cover";
import { MoveCard } from "../components/MoveCard";
import { PriorityPicker, ReminderPicker, WhenPicker } from "../components/TimeControls";
import { Badge, Button, Card, ErrorText, Input, Textarea, TierBadge, cn } from "../components/ui";
import { areaColor } from "../lib/areas";
import { STATUS, taskStatus } from "../lib/status";

export function TaskPage({
  taskId, onEdit, onChanged, onBack,
}: {
  taskId: number;
  onEdit: (id: number) => void;
  onChanged: () => void;
  onBack: () => void;
}) {
  const [t, setT] = useState<TaskDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = () => api<TaskDetail>(`/tasks/${taskId}/detail`).then(setT).catch((e) => setError(e.message));
  useEffect(() => { void load(); }, [taskId]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!t) {
    return (
      <div className="p-6">
        <ErrorText error={error} />
        {!error && <Loader2 className="animate-spin text-muted" />}
      </div>
    );
  }

  const patch = (body: Record<string, unknown>) =>
    api<{ task: unknown }>(`/tasks/${t.id}`, { method: "PATCH", json: body }).then(() => { void load(); onChanged(); });

  const st = taskStatus(t);
  const stColor = STATUS[st].color;
  const spent = Math.max(0, t.estimate_min - t.remaining_min);
  const pctTime = t.estimate_min ? Math.min(100, Math.round((spent / t.estimate_min) * 100)) : 0;
  const nextPlanned = t.upcoming.find((b) => b.status === "planned");

  return (
    <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_400px]">
      <div className="min-w-0 space-y-5">
        {/* Top Breadcrumb + Quick Meta */}
        <div className="flex flex-wrap items-center gap-2">
          <button onClick={onBack} className="rounded-xl border border-line bg-paper p-1.5 text-muted transition hover:border-accent/40 hover:text-ink" aria-label="Back">
            <ArrowLeft size={16} />
          </button>
          <TierBadge tier={t.tier} />
          <Badge className="border border-line bg-paper text-ink">
            <span className="mr-1.5 h-1.5 w-1.5 rounded-full" style={{ background: stColor }} />
            {STATUS[st].label}
          </Badge>
          {t.fixed && <Badge className="bg-accent-soft text-accent">📌 fixed {t.not_before ? hm(t.not_before) : ""}</Badge>}
          {t.importance >= 4 && (
            <Badge className={t.importance >= 5 ? "bg-s-missed/15 text-s-missed" : "bg-accent-soft text-accent"}>
              {t.importance >= 5 ? "must happen" : "high priority"}
            </Badge>
          )}
          {t.goal && <Badge className="bg-goal/15 text-goal">{t.goal.title}</Badge>}

          <div className="ml-auto flex items-center gap-2">
            {nextPlanned && t.status !== "done" && (
              <Button
                size="sm"
                variant="primary"
                onClick={() => api(`/blocks/${nextPlanned.id}/start`, { method: "POST" }).then(() => { void load(); onChanged(); })}
              >
                <Play size={12} /> Start block
              </Button>
            )}
            <Button size="sm" variant="outline" onClick={() => onEdit(t.id)}>
              <Pencil size={13} /> Edit schedule
            </Button>
          </div>
        </div>

        {/* Hero Title Card */}
        <section className="tile overflow-hidden p-0">
          <Cover title={t.title} area={t.area} className="h-20 rounded-none" />
          <div className="space-y-3 p-5">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="min-w-0 flex-1 space-y-1">
                <h1 className="font-display text-2xl font-semibold leading-tight text-ink">{t.title}</h1>
                <WhyField value={t.why} onSave={(why) => patch({ why })} />
              </div>
              <div className="text-right font-mono text-xs tabular-nums text-muted">
                <span className="text-sm font-semibold text-ink">{mins(t.remaining_min)}</span> left of {mins(t.estimate_min)}
                <div className="mt-1 h-1.5 w-28 overflow-hidden rounded-full bg-hover">
                  <div className="h-full rounded-full transition-all" style={{ width: `${pctTime}%`, background: areaColor(t.area) }} />
                </div>
              </div>
            </div>
            <AreaPicker area={t.area} onChange={(area) => patch({ area })} />
          </div>
        </section>

        <Subtasks t={t} onSave={(checklist) => patch({ checklist })} />
        <Notes t={t} onSave={(notes) => patch({ notes })} />
        <Suggests
          t={t}
          onResearched={() => void load()}
          onAdd={(title) => patch({ checklist: [...(t.checklist ?? []), { id: Math.random().toString(36).slice(2, 10), title, done: false }] })}
        />
      </div>

      <aside className="space-y-4">
        <Card className="space-y-3 p-4 text-sm">
          <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-muted">Properties & schedule</p>
          <div className="space-y-1.5 text-xs">
            <Row label="Time">{t.remaining_min} of {t.estimate_min} min left</Row>
            <Row label="Deadline">{t.deadline ? new Date(t.deadline).toLocaleString([], { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "none"}</Row>
            <Row label="When">{t.time_windows_text}</Row>
            <Row label="Energy">{t.cognitive_demand === "fresh_mind" ? "fresh mind" : "any time"}</Row>
          </div>
          <div className="space-y-2.5 border-t border-line pt-3">
            <WhenPicker
              startAt={t.fixed || t.not_before ? t.not_before : null}
              fixed={!!t.fixed}
              onChange={(v) =>
                patch({
                  not_before: v.start_at ? new Date(v.start_at).toISOString() : null,
                  fixed: !!v.start_at && v.fixed,
                  ...(v.fixed && t.remind_min == null ? { remind_min: 10 } : {}),
                })
              }
            />
            <PriorityPicker value={Math.max(3, Math.min(5, t.importance))} onChange={(importance) => patch({ importance })} />
            <ReminderPicker minutes={t.remind_min} alarm={!!t.alarm} onChange={(v) => patch(v)} />
          </div>
          {t.upcoming.length > 0 && (
            <div className="border-t border-line pt-2.5">
              <p className="mb-1.5 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-muted">
                <CalendarClock size={12} /> Upcoming blocks
              </p>
              <div className="space-y-1">
                {t.upcoming.map((b) => (
                  <p key={b.id} className="flex justify-between rounded-lg bg-surface-2 px-2.5 py-1 font-mono text-xs">
                    <span>{new Date(b.start_at).toLocaleDateString([], { weekday: "short", day: "numeric" })}</span>
                    <span className="text-muted">{hm(b.start_at)}–{hm(b.end_at)}</span>
                  </p>
                ))}
              </div>
            </div>
          )}
          {t.evidence.length > 0 && (
            <div className="flex flex-wrap gap-1 pt-1">
              {t.evidence.map((e) => <Badge key={e} className="bg-surface-2 text-muted">{e}</Badge>)}
            </div>
          )}
        </Card>

        {t.status !== "done" && <MoveCard taskId={t.id} onMoved={() => { void load(); onChanged(); }} />}
        <Knows t={t} onSave={(context) => patch({ context })} />
        <TaskAssistant t={t} onChanged={() => { void load(); onChanged(); }} />
      </aside>
    </div>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex gap-3">
      <span className="w-20 shrink-0 text-muted">{label}</span>
      <span className="text-ink">{children}</span>
    </div>
  );
}

function WhyField({ value, onSave }: { value: string; onSave: (v: string) => void }) {
  const [v, setV] = useState(value);
  useEffect(() => setV(value), [value]);
  return (
    <div className="flex items-center gap-2">
      <Target size={13} className="shrink-0 text-goal" />
      <Input
        className="border-transparent bg-transparent px-0 py-1 text-sm text-muted hover:border-line focus:border-accent"
        placeholder="Why does this matter?"
        value={v}
        onChange={(e) => setV(e.target.value)}
        onBlur={() => v !== value && onSave(v)}
      />
    </div>
  );
}

function Subtasks({ t, onSave }: { t: TaskDetail; onSave: (c: TaskDetail["checklist"]) => void }) {
  const [add, setAdd] = useState("");
  const [popped, setPopped] = useState<string | null>(null);
  const [burst, setBurst] = useState(0);
  const [openId, setOpenId] = useState<string | null>(null);
  const items = t.checklist ?? [];
  const saveNote = (id: string, notes: string) => {
    const cur = items.find((x) => x.id === id);
    if (cur && (cur.notes ?? "") !== notes) onSave(items.map((x) => (x.id === id ? { ...x, notes } : x)));
  };
  const done = items.filter((c) => c.done).length;

  return (
    <Card className="space-y-3 p-5">
      <div className="flex items-center gap-3">
        <h2 className="text-sm font-semibold">Subtasks</h2>
        {items.length > 0 && <span className="font-mono text-xs tabular-nums text-muted">{done}/{items.length}</span>}
        {items.length > 0 && (
          <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-hover">
            <div className="h-full rounded-full bg-accent transition-all" style={{ width: `${(done / items.length) * 100}%` }} />
          </div>
        )}
      </div>

      <ul className="relative space-y-1.5">
        <Burst trigger={burst} color={areaColor(t.area)} />
        {items.map((c) => (
          <li key={c.id} className={cn("rounded-xl border border-line/50 bg-surface-2/50", openId === c.id && "border-accent/40 bg-surface-2")}>
            <div className="group flex items-center gap-2.5 px-3 py-2">
              <button
                onClick={() => {
                  const next = items.map((x) => (x.id === c.id ? { ...x, done: !x.done } : x));
                  if (!c.done) { setPopped(c.id); if (next.every((x) => x.done)) setBurst((n) => n + 1); }
                  onSave(next);
                }}
                className={cn("relative flex h-4 w-4 shrink-0 items-center justify-center rounded-full border transition-colors", c.id === popped && c.done && "tick-pop")}
                style={c.done ? { background: areaColor(t.area), borderColor: areaColor(t.area), color: "white" } : { borderColor: "var(--color-muted)" }}
              >
                {c.done && <Check size={10} />}
              </button>
              <button
                onClick={() => setOpenId(openId === c.id ? null : c.id)}
                title="Open step notes"
                className={cn("flex flex-1 items-center gap-1.5 text-left text-sm", c.done && "text-muted line-through")}
              >
                {c.title}
                {c.notes?.trim() && <NotebookPen size={12} className="shrink-0 text-accent" />}
              </button>
              <button className="invisible text-muted hover:text-s-missed group-hover:visible" aria-label="Remove" onClick={() => onSave(items.filter((x) => x.id !== c.id))}>
                <X size={14} />
              </button>
            </div>
            {openId === c.id && (
              <div className="border-t border-line/60 px-3 pb-3 pt-2">
                <Textarea
                  autoFocus
                  defaultValue={c.notes ?? ""}
                  onBlur={(e) => saveNote(c.id, e.target.value)}
                  placeholder="What you did, your approach, links, what's left… (Tempus reads this too)"
                  className="min-h-20 text-sm"
                />
                <p className="mt-1 text-[11px] text-muted">Saved when you click away.</p>
              </div>
            )}
          </li>
        ))}
      </ul>

      <form
        className="flex items-center gap-2 rounded-xl border border-dashed border-line px-3 py-1.5"
        onSubmit={(e) => {
          e.preventDefault();
          if (add.trim()) {
            onSave([...items, { id: Math.random().toString(36).slice(2, 10), title: add.trim(), done: false }]);
            setAdd("");
          }
        }}
      >
        <Plus size={14} className="text-muted" />
        <Input className="border-transparent bg-transparent px-0 py-1 hover:border-transparent focus:ring-0" placeholder="Add a subtask…" value={add} onChange={(e) => setAdd(e.target.value)} />
      </form>
    </Card>
  );
}

// Tempus's suggestions, kept apart from your notes.
function Suggests({ t, onAdd, onResearched }: { t: TaskDetail; onAdd: (title: string) => void; onResearched: () => void }) {
  const ai = t.ai ?? {};
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const research = async () => {
    setBusy(true);
    setNote(null);
    try {
      const r = await api<{ tips?: unknown[]; skipped?: string }>(`/tasks/${t.id}/research`, { method: "POST" });
      setNote(r.skipped ?? (r.tips?.length ? null : "Nothing solid found this time."));
      onResearched();
    } catch (e) {
      setNote((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card className="space-y-3 p-5" style={{ borderColor: "color-mix(in srgb, var(--color-accent) 35%, var(--color-line))" }}>
      <p className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-accent">
        <Sparkles size={13} /> Tempus suggests
      </p>
      {ai.approach && <p className="text-sm leading-relaxed text-ink/90">{ai.approach}</p>}
      {!!ai.tips?.length && (
        <ul className="list-disc space-y-1 pl-5 text-sm text-muted">
          {ai.tips.map((x) => <li key={x}>{x}</li>)}
        </ul>
      )}
      {!!ai.steps?.length && (
        <ul className="space-y-1.5 pt-1">
          {ai.steps.map((x) => (
            <li key={x} className="flex items-center gap-2 rounded-xl border border-line/60 bg-surface-2 px-3 py-2 text-sm">
              <span className="flex-1">{x}</span>
              <Button size="sm" variant="soft" onClick={() => onAdd(x)}><Plus size={13} /> Add</Button>
            </li>
          ))}
        </ul>
      )}
      {!!ai.research?.length && (
        <div className="space-y-1.5 border-t border-line pt-3">
          <p className="text-[11px] font-semibold uppercase tracking-wider text-muted">From research</p>
          {ai.research.map((r) => (
            <p key={r.url} className="text-sm leading-snug">
              {r.tip}{" "}
              <a className="text-accent hover:underline" href={r.url} target="_blank" rel="noreferrer">{r.title}</a>
            </p>
          ))}
        </div>
      )}
      <div className="flex items-center gap-2 pt-1">
        <p className="flex-1 text-[11px] text-muted">Update your notes and suggestions adapt automatically.</p>
        <Button size="sm" variant="outline" disabled={busy} onClick={() => void research()}>
          {busy ? "Researching…" : "Research this task"}
        </Button>
      </div>
      {note && <p className="text-xs text-muted">{note}</p>}
    </Card>
  );
}

// Render Markdown headings & lists cleanly while keeping editing one click away.
function Notes({ t, onSave }: { t: TaskDetail; onSave: (n: string) => void }) {
  const [v, setV] = useState(t.notes);
  const [editing, setEditing] = useState(!t.notes.trim());
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    setV(t.notes);
    setEditing(!t.notes.trim());
  }, [t.id, t.notes]);

  const commit = () => {
    if (v !== t.notes) {
      onSave(v);
      setSaved(true);
    }
    if (v.trim()) setEditing(false);
  };

  return (
    <Card className="space-y-3 p-5">
      <div className="flex items-center justify-between">
        <h2 className="flex items-center gap-2 text-sm font-semibold">
          Notes {saved && <span className="text-xs font-normal text-s-progress">saved</span>}
        </h2>
        <div className="flex items-center gap-1.5">
          {!editing && (
            <Button size="sm" variant="ghost" onClick={() => setEditing(true)}>
              <Pencil size={12} /> Edit
            </Button>
          )}
          {editing && t.notes.trim() && (
            <Button size="sm" variant="soft" onClick={commit}>Done</Button>
          )}
        </div>
      </div>

      {editing ? (
        <Textarea
          className="min-h-[260px] font-[inherit] leading-relaxed"
          placeholder="Everything about this task: plan, links, what you tried, what's left. Tempus reads it when it helps you."
          value={v}
          onChange={(e) => { setV(e.target.value); setSaved(false); }}
          onBlur={commit}
        />
      ) : (
        <div
          onClick={() => setEditing(true)}
          className="cursor-text space-y-2 rounded-xl border border-line/50 bg-surface-2/40 p-4 text-sm leading-relaxed"
        >
          {v.split("\n").map((line, i) => {
            const trimmed = line.trim();
            if (!trimmed) return <div key={i} className="h-1.5" />;
            if (trimmed.startsWith("## ")) {
              return <h3 key={i} className="pt-2 text-xs font-semibold uppercase tracking-wider text-accent">{trimmed.slice(3)}</h3>;
            }
            if (trimmed.startsWith("# ")) {
              return <h3 key={i} className="pt-1 text-base font-semibold text-ink">{trimmed.slice(2)}</h3>;
            }
            if (trimmed.startsWith("- ") || trimmed.startsWith("* ")) {
              return <p key={i} className="flex gap-2 pl-1 text-ink/90"><span className="text-muted">•</span><span>{trimmed.slice(2)}</span></p>;
            }
            return <p key={i} className="text-ink/90">{line}</p>;
          })}
        </div>
      )}
    </Card>
  );
}

function Knows({ t, onSave }: { t: TaskDetail; onSave: (c: Record<string, string>) => void }) {
  const entries = Object.entries(t.context ?? {});
  return (
    <Card className="space-y-2.5 p-4 text-sm">
      <p className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.14em] text-muted">
        <Brain size={12} /> What Tempus knows
      </p>
      {entries.length === 0 && (
        <p className="text-xs text-muted">Nothing yet. Tell it in chat what "done" means, what you need, or what's blocking you.</p>
      )}
      {entries.map(([k, v]) => (
        <div key={k} className="group flex items-start gap-2 rounded-xl bg-surface-2/60 px-2.5 py-2 text-xs">
          <span className="w-24 shrink-0 text-muted">{k.replace(/_/g, " ")}</span>
          <span className="flex-1 text-ink">{v}</span>
          <button
            className="invisible text-muted hover:text-s-missed group-hover:visible"
            title="Forget this"
            onClick={() => {
              const next = { ...t.context };
              delete next[k];
              onSave(next);
            }}
          >
            <X size={13} />
          </button>
        </div>
      ))}
    </Card>
  );
}

function TaskAssistant({ t, onChanged }: { t: TaskDetail; onChanged: () => void }) {
  const [sid, setSid] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api<ChatSessionInfo>("/chat/sessions", { json: { focus_kind: "task", focus_id: t.id } })
      .then((x) => setSid(x.id))
      .catch((e) => setError(e.message));
  }, [t.id]);

  return (
    <Card className="flex h-[62vh] flex-col p-0">
      <p className="flex items-center gap-1.5 border-b border-line px-4 py-3 text-[11px] font-semibold uppercase tracking-[0.14em] text-muted">
        <Sparkles size={12} className="text-accent" /> Talk about this task
      </p>
      <ErrorText error={error} />
      {sid && (
        <AssistantChat
          sessionId={sid}
          onChanged={onChanged}
          className="min-h-0 flex-1"
          placeholder={`About “${t.title}”…`}
          starters={[
            "Break it down for me",
            "I can't finish this today, move it to tomorrow evening",
            "Remind me 10 minutes before",
          ]}
        />
      )}
    </Card>
  );
}
