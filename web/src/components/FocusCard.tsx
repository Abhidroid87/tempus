import { CheckCircle2, Circle, Maximize2, Pause, Play, Square, Target } from "lucide-react";
import { useEffect, useState } from "react";
import type { Block, Dashboard, PatternCheck, TaskDetail } from "../api";
import { TrackRecord } from "./ChatDrawer";
import { api, hm, mins } from "../api";
import { Badge, Button, Card, Choice, Dialog, ErrorText, Input, Textarea, TierBadge } from "./ui";

// The hero: what you're on (or what's next), why it matters, subtasks, notes, comments,
// and the three actions that feed the cognitive loop (start, honest pause, rated finish).
export function FocusCard({ dash, onChanged, onEdit, onFocus }: { dash: Dashboard; onChanged: () => void; onEdit: (id: number) => void; onFocus?: () => void }) {
  const block = dash.current ?? dash.next.find((b) => b.kind !== "routine") ?? null;
  const [detail, setDetail] = useState<TaskDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [dialog, setDialog] = useState<"pause" | "done" | null>(null);

  const taskId = block?.task_id ?? null;
  useEffect(() => {
    if (!taskId) { setDetail(null); return; }
    const fromDash = dash.focus && "id" in dash.focus && dash.focus.id === taskId ? (dash.focus as TaskDetail) : null;
    if (fromDash) { setDetail(fromDash); return; }
    api<TaskDetail>(`/tasks/${taskId}/detail`).then(setDetail).catch((e) => setError(e.message));
  }, [taskId, dash]);

  async function act(fn: () => Promise<unknown>) {
    setError(null);
    try {
      await fn();
      onChanged();
    } catch (e) {
      setError((e as Error).message);
    }
  }

  if (!block) {
    return (
      <Card className="flex min-h-48 flex-col items-center justify-center text-center">
        <p className="text-lg font-semibold">Nothing scheduled right now</p>
        <p className="text-sm text-muted">Add a task or drop a plan into the chat; the solver will find it a slot.</p>
      </Card>
    );
  }

  const active = block.status === "active";
  const isNow = dash.current?.id === block.id;
  const anchorFocus = dash.focus && "anchor" in dash.focus && dash.focus.anchor ? dash.focus : null;
  const why = detail?.why || detail?.goal?.why || block.why || anchorFocus?.anchor.why;

  return (
    <Card className="space-y-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-xs font-medium uppercase tracking-wide text-muted">
            {active ? "In progress" : isNow ? "Now" : `Next · ${hm(block.start_at)}`}
          </p>
          <h2 className="mt-0.5 text-xl font-semibold leading-tight">{block.title}</h2>
          <p className="mt-1 flex flex-wrap items-center gap-2 text-sm text-muted">
            {detail && <TierBadge tier={detail.tier} />}
            <span>{hm(block.start_at)}–{hm(block.end_at)}</span>
            {detail && <span>· {mins(detail.remaining_min)} left of {mins(detail.estimate_min)}</span>}
            {detail?.deadline && <span>· due {new Date(detail.deadline).toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" })}</span>}
            {detail && detail.time_windows_text !== "any" && <Badge className="bg-wash">{detail.time_windows_text}</Badge>}
          </p>
        </div>
        <div className="flex shrink-0 gap-2">
          {!active && block.status === "planned" && (
            <Button variant="primary" onClick={() => act(() => api(`/blocks/${block.id}/start`, { method: "POST" }))}>
              <Play size={14} /> Start
            </Button>
          )}
          {active && block.task_id && <Button onClick={() => setDialog("pause")}><Pause size={14} /> Pause</Button>}
          {(active || isNow) && <Button variant={active ? "primary" : "outline"} onClick={() => setDialog("done")}><Square size={14} /> Complete</Button>}
          {onFocus && (active || isNow) && <Button variant="ghost" onClick={onFocus} title="Focus mode"><Maximize2 size={14} /> Focus</Button>}
          {detail && <Button variant="ghost" onClick={() => onEdit(detail.id)}>Edit</Button>}
        </div>
      </div>

      {why && (
        <div className="flex gap-2 rounded-lg border-l-4 border-goal bg-goal/10 px-3 py-2 text-sm">
          <Target size={16} className="mt-0.5 shrink-0 text-goal" />
          <div>
            <span className="font-medium">Why this matters: </span>{why}
            {(detail?.goal ?? anchorFocus?.goal) && <span className="text-muted"> · serves <b>{(detail?.goal ?? anchorFocus?.goal)!.title}</b></span>}
          </div>
        </div>
      )}

      {detail && detail.evidence.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {detail.evidence.map((e) => <Badge key={e} className="bg-accent/10 text-accent">{e}</Badge>)}
        </div>
      )}

      {detail && <Checklist detail={detail} onSaved={setDetail} />}
      {detail && <Notes detail={detail} onSaved={setDetail} />}
      <ErrorText error={error} />

      <PauseDialog open={dialog === "pause"} block={block} onClose={() => setDialog(null)} onDone={onChanged} />
      <CompleteDialog open={dialog === "done"} block={block} onClose={() => setDialog(null)} onDone={onChanged} />
    </Card>
  );
}

function Checklist({ detail, onSaved }: { detail: TaskDetail; onSaved: (d: TaskDetail) => void }) {
  const [title, setTitle] = useState("");
  const save = async (checklist: TaskDetail["checklist"]) => {
    await api(`/tasks/${detail.id}`, { method: "PATCH", json: { checklist } });
    onSaved({ ...detail, checklist });
  };
  return (
    <div>
      <p className="mb-1 text-xs font-medium text-muted">Subtasks</p>
      <ul className="space-y-1">
        {detail.checklist.map((c) => (
          <li key={c.id}>
            <button className="flex items-center gap-2 text-sm" onClick={() => save(detail.checklist.map((x) => (x.id === c.id ? { ...x, done: !x.done } : x)))}>
              {c.done ? <CheckCircle2 size={16} className="text-accent" /> : <Circle size={16} className="text-muted" />}
              <span className={c.done ? "text-muted line-through" : ""}>{c.title}</span>
            </button>
          </li>
        ))}
      </ul>
      <form className="mt-1.5" onSubmit={(e) => {
        e.preventDefault();
        if (title.trim()) save([...detail.checklist, { id: crypto.randomUUID(), title: title.trim(), done: false }]).then(() => setTitle(""));
      }}>
        <Input placeholder="+ Add a subtask" value={title} onChange={(e) => setTitle(e.target.value)} />
      </form>
    </div>
  );
}

function Notes({ detail, onSaved }: { detail: TaskDetail; onSaved: (d: TaskDetail) => void }) {
  const [notes, setNotes] = useState(detail.notes);
  const [comment, setComment] = useState("");
  useEffect(() => { setNotes(detail.notes); }, [detail.id, detail.notes]);
  return (
    <div className="grid gap-3 md:grid-cols-2">
      <div>
        <p className="mb-1 text-xs font-medium text-muted">Notes</p>
        <Textarea value={notes} placeholder="Working notes (saved when you click away)"
          onChange={(e) => setNotes(e.target.value)}
          onBlur={() => notes !== detail.notes && api(`/tasks/${detail.id}`, { method: "PATCH", json: { notes } }).then(() => onSaved({ ...detail, notes }))} />
      </div>
      <div>
        <p className="mb-1 text-xs font-medium text-muted">Comments</p>
        <ul className="mb-1.5 max-h-28 space-y-1 overflow-y-auto text-sm">
          {detail.comments.map((c) => (
            <li key={c.id} className="rounded bg-wash px-2 py-1">
              {c.body} <span className="text-[11px] text-muted">· {c.source}{c.intent && c.intent !== "note" ? ` · read as ${c.intent}` : ""}</span>
            </li>
          ))}
        </ul>
        <form onSubmit={(e) => {
          e.preventDefault();
          if (comment.trim()) api<TaskDetail>(`/tasks/${detail.id}/comments`, { json: { body: comment } }).then((d) => { onSaved(d); setComment(""); });
        }}>
          <Input placeholder="Add a comment" value={comment} onChange={(e) => setComment(e.target.value)} />
        </form>
      </div>
    </div>
  );
}

const REASONS = [
  { value: "lost_focus", label: "Lost focus" }, { value: "sleepy", label: "Sleepy" },
  { value: "urgent_work", label: "Urgent work" }, { value: "blocked", label: "Blocked" },
] as const;

export function PauseDialog({ open, block, onClose, onDone }: { open: boolean; block: Block; onClose: () => void; onDone: () => void }) {
  const [reason, setReason] = useState<(typeof REASONS)[number]["value"]>("lost_focus");
  const [mode, setMode] = useState<"later" | "immediate">("later");
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [record, setRecord] = useState<PatternCheck | null>(null);
  useEffect(() => {
    if (open && block.task_id) api<PatternCheck>(`/tasks/${block.task_id}/patterns?action=pause`).then(setRecord).catch(() => setRecord(null));
  }, [open, block.task_id]);
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()} title="Pause: what's the honest reason?">
      <div className="space-y-3">
        {record && record.insights.length > 0 && <TrackRecord check={record} />}
        <Choice value={reason} options={[...REASONS]} onChange={setReason} />
        <Choice value={mode} options={[{ value: "later", label: "Resume later (≥1h)" }, { value: "immediate", label: "Resume after a 5-min break" }]} onChange={setMode} />
        <Textarea placeholder="Optional note" value={note} onChange={(e) => setNote(e.target.value)} />
        <ErrorText error={error} />
        <Button variant="primary" onClick={() => api(`/blocks/${block.id}/pause`, { json: { reason, resume_mode: mode, note } })
          .then(() => { onClose(); onDone(); }).catch((e) => setError(e.message))}>
          Pause and reschedule the rest
        </Button>
      </div>
    </Dialog>
  );
}

const DIFFICULTY = [
  { value: "easy", label: "Easy" }, { value: "balanced", label: "Balanced" },
  { value: "hard", label: "Hard" }, { value: "unexpected", label: "Unexpected" },
] as const;

export function CompleteDialog({ open, block, onClose, onDone }: { open: boolean; block: Block; onClose: () => void; onDone: () => void }) {
  const [difficulty, setDifficulty] = useState<(typeof DIFFICULTY)[number]["value"]>("balanced");
  const [comment, setComment] = useState("");
  const [finished, setFinished] = useState(true);
  const [error, setError] = useState<string | null>(null);
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()} title="How did it go?">
      <div className="space-y-3">
        <Choice value={difficulty} options={[...DIFFICULTY]} onChange={setDifficulty} />
        {block.task_id && (
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={finished} onChange={(e) => setFinished(e.target.checked)} /> The whole task is finished
          </label>
        )}
        <Textarea placeholder="What helped or got in the way? (feeds your evidence chips)" value={comment} onChange={(e) => setComment(e.target.value)} />
        <ErrorText error={error} />
        <Button variant="primary" onClick={() => api(`/blocks/${block.id}/complete`, { json: { difficulty, comment, task_finished: finished } })
          .then(() => { onClose(); onDone(); }).catch((e) => setError(e.message))}>
          Log it
        </Button>
      </div>
    </Dialog>
  );
}
