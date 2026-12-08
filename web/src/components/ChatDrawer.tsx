import { Loader2, Send, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { ChatMsg, Option, Question, Verification, WaitingFor } from "../api";
import { api } from "../api";
import { VerificationPanel } from "./TaskForm";
import { Button, ErrorText, Input, cn } from "./ui";

// Chat: the local model routes your message; plans go through Draft -> Confirm -> Lock,
// single tasks come back as a verified draft. Nothing is scheduled until you press a button.
export function ChatDrawer({ open, onClose, onChanged, onGhost }: {
  open: boolean; onClose: () => void; onChanged: () => void; onGhost: (g: Verification["ghost"] | null) => void;
}) {
  const [msgs, setMsgs] = useState<ChatMsg[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => { if (open) api<ChatMsg[]>("/chat").then(setMsgs).catch((e) => setError(e.message)); }, [open]);
  // Braces matter: scrollIntoView now returns a Promise in Chromium, and an effect that returns
  // anything but a function crashes React when it runs the "cleanup".
  useEffect(() => { void end.current?.scrollIntoView({ behavior: "smooth" }); }, [msgs, busy]);

  async function send() {
    const message = text.trim();
    if (!message) return;
    setText(""); setBusy(true); setError(null);
    setMsgs((m) => [...m, { id: -Date.now(), role: "user", content: message, card: null, created_at: new Date().toISOString() }]);
    try {
      const replies = await api<ChatMsg[]>("/chat", { json: { message } });
      setMsgs((m) => [...m, ...replies]);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <aside className={cn("fixed inset-y-0 right-0 z-30 flex w-full max-w-md flex-col border-l border-line bg-paper shadow-xl transition-transform",
      open ? "translate-x-0" : "translate-x-full")} aria-hidden={!open}>
      <header className="flex items-center justify-between border-b border-line px-4 py-3">
        <div>
          <p className="font-semibold">Plan with Tempus</p>
          <p className="text-xs text-muted">Local model · slow by design (CPU-capped)</p>
        </div>
        <button onClick={onClose} className="rounded p-1 hover:bg-wash" aria-label="Close chat"><X size={18} /></button>
      </header>
      <div className="flex-1 space-y-3 overflow-y-auto p-4">
        {msgs.length === 0 && (
          <p className="text-sm text-muted">Try: “Ship my portfolio site by Friday, evenings only” or “Call the bank tomorrow, 15 min”.</p>
        )}
        {msgs.map((m) => (
          <div key={m.id} className={cn("max-w-[92%] rounded-lg px-3 py-2 text-sm", m.role === "user" ? "ml-auto bg-ink text-paper" : "bg-wash")}>
            <p className="whitespace-pre-wrap">{m.content}</p>
            {m.card?.kind === "task_verification" && (
              <TaskDraftCard draft={m.card.draft} v={m.card.verification} onLocked={onChanged} onGhost={onGhost} />
            )}
            {m.card?.kind === "strategy" && <StrategyCard strategyId={m.card.strategy_id} initial={m.card.waiting_for} onChanged={onChanged} />}
          </div>
        ))}
        {busy && <p className="flex items-center gap-2 text-sm text-muted"><Loader2 size={14} className="animate-spin" /> Thinking locally…</p>}
        <ErrorText error={error} />
        <div ref={end} />
      </div>
      <form className="flex gap-2 border-t border-line p-3" onSubmit={(e) => { e.preventDefault(); send(); }}>
        <Input value={text} onChange={(e) => setText(e.target.value)} placeholder="Add a plan, a task, or ask…" disabled={busy} />
        <Button variant="primary" disabled={busy || !text.trim()} aria-label="Send"><Send size={14} /></Button>
      </form>
    </aside>
  );
}

function TaskDraftCard({ draft, v, onLocked, onGhost }: {
  draft: Record<string, unknown>; v: Verification; onLocked: () => void; onGhost: (g: Verification["ghost"] | null) => void;
}) {
  const [state, setState] = useState<"draft" | "locked" | "error">("draft");
  return (
    <div className="mt-2 space-y-2">
      <VerificationPanel v={v} />
      {state === "draft" && (
        <div className="flex gap-2">
          <Button variant="ghost" onClick={() => onGhost(v.ghost)}>Preview on timeline</Button>
          <Button variant="primary" disabled={!v.lockable}
            onClick={() => api("/tasks", { json: draft }).then(() => { setState("locked"); onGhost(null); onLocked(); }).catch(() => setState("error"))}>
            Lock in
          </Button>
        </div>
      )}
      {state === "locked" && <p className="text-xs text-muted">Locked and scheduled.</p>}
      {state === "error" && <p className="text-xs text-tier1">Couldn't lock it; the plan may have changed. Ask again.</p>}
    </div>
  );
}

function StrategyCard({ strategyId, initial, onChanged }: { strategyId: number; initial: WaitingFor | null; onChanged: () => void }) {
  const [waiting, setWaiting] = useState<WaitingFor | null>(initial);
  const [status, setStatus] = useState<string>("negotiating");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => { // cards from earlier sessions show the negotiation's current state
    api<{ strategy: { status: string }; waiting_for: WaitingFor | null }>(`/strategies/${strategyId}`)
      .then((r) => { setStatus(r.strategy.status); setWaiting(r.waiting_for); }).catch(() => undefined);
  }, [strategyId]);

  async function step(path: "answer" | "confirm", body: unknown) {
    setBusy(true); setError(null);
    try {
      const r = await api<{ strategy: { status: string }; waiting_for: WaitingFor | null }>(`/strategies/${strategyId}/${path}`, { json: body });
      setStatus(r.strategy.status); setWaiting(r.waiting_for);
      if (r.strategy.status === "locked") onChanged();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (status === "locked") return <p className="mt-2 text-xs font-medium">Locked into your schedule ✓</p>;
  if (status === "rejected") return <p className="mt-2 text-xs text-muted">Rejected; nothing was scheduled.</p>;
  if (!waiting) return null;
  return (
    <div className="mt-2 space-y-2">
      {waiting.kind === "questions" && waiting.questions && (
        <Questions draft={waiting.draft} questions={waiting.questions} busy={busy} onSubmit={(answers) => step("answer", { answers })} />
      )}
      {waiting.kind === "options" && waiting.options && (
        <Options options={waiting.options} busy={busy}
          onChoose={(key) => step("confirm", { option: key })} onReject={() => step("confirm", { reject: true })} />
      )}
      {busy && <p className="flex items-center gap-2 text-xs text-muted"><Loader2 size={12} className="animate-spin" /> Pricing options with the solver…</p>}
      <ErrorText error={error} />
    </div>
  );
}

function Questions({ draft, questions, busy, onSubmit }: {
  draft?: WaitingFor["draft"]; questions: Question[]; busy: boolean; onSubmit: (a: Record<string, string>) => void;
}) {
  const [a, setA] = useState<Record<string, string>>(() =>
    Object.fromEntries(questions.map((q) => [q.key, q.default ?? (q.choices?.length ? q.choices[0] : "")])));
  return (
    <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); onSubmit(a); }}>
      {draft && (
        <ul className="rounded bg-paper p-2 text-xs">
          {draft.tasks.map((t, i) => <li key={i}>{i + 1}. {t.title} · {t.estimate_min} min · {t.cognitive_demand.replace("_", " ")}</li>)}
        </ul>
      )}
      {questions.map((q) => (
        <label key={q.key} className="block text-xs">
          <span className="font-medium">{q.question}</span>
          {q.choices?.length ? (
            <select className="mt-1 w-full rounded border border-line bg-paper px-2 py-1" value={a[q.key]} onChange={(e) => setA({ ...a, [q.key]: e.target.value })}>
              {q.choices.map((c) => <option key={c} value={c}>{c || "— none —"}</option>)}
            </select>
          ) : (
            <input className="mt-1 w-full rounded border border-line bg-paper px-2 py-1" type={q.type === "date" ? "date" : "text"}
              value={a[q.key]} onChange={(e) => setA({ ...a, [q.key]: e.target.value })} />
          )}
        </label>
      ))}
      <Button variant="primary" disabled={busy}>Price the options</Button>
    </form>
  );
}

function Options({ options, busy, onChoose, onReject }: { options: Option[]; busy: boolean; onChoose: (k: string) => void; onReject: () => void }) {
  return (
    <div className="space-y-2">
      {options.map((o) => (
        <div key={o.key} className={cn("rounded border bg-paper p-2", o.recommended ? "border-accent" : "border-line")}>
          <p className="text-xs font-semibold">Option {o.key}: {o.label}{o.recommended && " · matches your mode"}</p>
          <p className="mt-0.5 text-xs text-muted">{o.tradeoff}</p>
          <Button className="mt-1.5" disabled={busy} onClick={() => onChoose(o.key)}>Lock {o.key}</Button>
        </div>
      ))}
      <Button variant="ghost" disabled={busy} onClick={onReject}>Reject: don't schedule</Button>
    </div>
  );
}
