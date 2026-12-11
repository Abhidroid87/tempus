import { AlertTriangle, Check, ChevronDown, ChevronRight, Loader2, Send, Undo2, X } from "lucide-react";
import { TalkMore } from "./TalkMore";
import { ChatStars } from "./tb";
import { useCallback, useEffect, useRef, useState } from "react";
import type { AssistantCard, AssistantMsg, ChatSessionInfo } from "../api";
import { api, hm } from "../api";
import { openFocus } from "../lib/chatKind";
import { openTaskPage } from "../lib/router";
import { MicButton } from "./MicButton";
import { Button, ErrorText, Input, cn } from "./ui";

type Mode = "auto" | "ask";
const MODE_KEY = "tempus.chatMode";
const readMode = (): Mode => { try { return localStorage.getItem(MODE_KEY) === "ask" ? "ask" : "auto"; } catch { return "auto"; } };

// One conversation with the assistant (main Chat page and each task's page). The assistant changes things
// itself and shows what really happened, with Undo; "Ask before changing" turns that into Apply/Discard.
// Every reply can show how it was made: the pipeline stages and which skills it read or wrote.
export function AssistantChat({ sessionId, onChanged, onSession, starters, placeholder, prefill, className }: {
  sessionId: number; onChanged?: () => void; onSession?: (s: ChatSessionInfo) => void;
  starters?: string[]; placeholder?: string; prefill?: string; className?: string;
}) {
  const [session, setSession] = useState<ChatSessionInfo | null>(null);
  const [msgs, setMsgs] = useState<AssistantMsg[]>([]);
  const [text, setText] = useState(prefill ?? "");
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [mode, setMode] = useState<Mode>(readMode);
  const end = useRef<HTMLDivElement>(null);

  const load = useCallback(async () => {
    const s = await api<ChatSessionInfo>(`/chat/sessions/${sessionId}`);
    setSession(s); setMsgs(s.messages ?? []); onSession?.(s);
  }, [sessionId]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { setMsgs([]); setError(null); void load().catch((e) => setError(e.message)); }, [load]);
  useEffect(() => { if (prefill) setText(prefill); }, [prefill]);
  useEffect(() => { void end.current?.scrollIntoView({ block: "nearest" }); }, [msgs.length, busy]);

  const run = async (label: string, call: () => Promise<unknown>) => {
    setBusy(label); setError(null);
    try { await call(); await load(); onChanged?.(); }
    catch (e) { setError((e as Error).message); }
    finally { setBusy(null); }
  };
  const send = (body = text.trim()) => {
    if (!body || busy) return;
    setText("");
    setMsgs((m) => [...m, { id: -1, session_id: sessionId, role: "user", content: body, card: null, created_at: new Date().toISOString() }]);
    void run("Thinking", () => api(`/chat/sessions/${sessionId}/messages`, { json: { message: body, mode } }))
      .then(() => undefined);
  };
  const setModeSaved = (m: Mode) => { setMode(m); try { localStorage.setItem(MODE_KEY, m); } catch { /* private window */ } };

  return (
    <div className={cn("relative isolate flex min-h-0 flex-col overflow-hidden", className)}>
      <ChatStars />
      <div className="flex items-center gap-2 border-b border-line px-4 py-2 text-xs text-muted">
        <span className="truncate">{session?.focus_label}</span>
        {session && openFocus(session) && (
          <button onClick={openFocus(session)!.go} className="shrink-0 rounded-full border border-line px-2 py-0.5 text-[11px] text-ink hover:bg-hover">
            {openFocus(session)!.label} ↗
          </button>
        )}
        <label className="ml-auto flex cursor-pointer items-center gap-1.5" title="When on, changes wait for you to press Apply">
          <input type="checkbox" checked={mode === "ask"} onChange={(e) => setModeSaved(e.target.checked ? "ask" : "auto")} />
          Ask before changing
        </label>
      </div>
      <div className="flex-1 space-y-3 overflow-y-auto p-4">
        {msgs.length === 0 && !busy && starters && (
          <div className="space-y-1.5 text-xs text-muted">
            <p>Try:</p>
            {starters.map((s) => (
              <button key={s} onClick={() => send(s)} className="block rounded-full border border-line px-3 py-1 text-left hover:bg-hover">{s}</button>
            ))}
          </div>
        )}
        {msgs.map((m) => (
          <Bubble key={m.id === -1 ? `p${m.content}` : m.id} m={m} busy={!!busy}
            onUndo={() => run("Undoing", () => api(`/chat/messages/${m.id}/undo`, { method: "POST" }))}
            onApply={() => run("Applying", () => api(`/chat/sessions/${sessionId}/apply`, { method: "POST" }))}
            onDiscard={() => run("", () => api(`/chat/sessions/${sessionId}/discard`, { method: "POST" }))}
            onRemove={(id) => run("", () => api(`/chat/sessions/${sessionId}/pending/remove`, { json: { action_id: id } }))}
            onChoose={(kind, id) => run("Thinking", () => api(`/chat/messages/${m.id}/choose`, { json: { kind, id, mode } }))}
            onTalk={(p) => { setText(p); input.current?.focus(); }} />
        ))}
        {busy && <div className="ai-aura flex w-fit items-center gap-2 rounded-2xl bg-wash px-3 py-2 text-xs text-muted"><Loader2 size={12} className="animate-spin" /> {busy}…</div>}
        <ErrorText error={error} />
        <div ref={end} />
      </div>
      <form className="flex gap-2 border-t border-line p-3" onSubmit={(e) => { e.preventDefault(); send(); }}>
        <MicButton onText={(t) => setText((x) => (x ? `${x} ${t}` : t))} />
        <Input ref={input} value={text} onChange={(e) => setText(e.target.value)} placeholder={placeholder ?? "Message Tempus…"} disabled={!!busy} />
        <Button variant="primary" disabled={!!busy || !text.trim()} aria-label="Send"><Send size={14} /></Button>
      </form>
    </div>
  );
}

function Bubble({ m, busy, onUndo, onApply, onDiscard, onRemove, onChoose, onTalk }: {
  m: AssistantMsg; busy: boolean; onUndo: () => void; onApply: () => void; onDiscard: () => void;
  onRemove: (id: string) => void; onChoose: (kind: "task" | "new", id?: number) => void; onTalk: (prefill: string) => void;
}) {
  const mine = m.role === "user";
  return (
    <div className={cn("max-w-[88%] space-y-2", mine && "ml-auto")}>
      {m.content && (
        <div className={cn("whitespace-pre-wrap rounded-2xl px-3.5 py-2 text-sm", mine ? "bg-ink text-paper" : "bg-wash")}>{m.content}</div>
      )}
      {m.card && <CardView card={m.card} busy={busy} onUndo={onUndo} onApply={onApply} onDiscard={onDiscard} onRemove={onRemove} onChoose={onChoose} onTalk={onTalk} />}
      <p className={cn("px-1 text-[10px] text-muted", mine && "text-right")}>{hm(m.created_at)}</p>
    </div>
  );
}

function CardView({ card, busy, onUndo, onApply, onDiscard, onRemove, onChoose, onTalk }: {
  card: AssistantCard; busy: boolean; onUndo: () => void; onApply: () => void; onDiscard: () => void;
  onRemove: (id: string) => void; onChoose: (kind: "task" | "new", id?: number) => void; onTalk: (prefill: string) => void;
}) {
  return (
    <div className="space-y-2">
      {card.kind === "changes" && (
        <div className={cn("rounded-2xl border p-3 text-sm", card.status === "undone" || card.status === "superseded" ? "border-line opacity-60" : "border-accent/30 bg-accent/5")}>
          <p className="mb-1.5 text-xs font-medium uppercase tracking-wide text-muted">
            {{ applied: "Changed", pending: "Waiting for Apply", undone: "Undone", superseded: "Replaced" }[card.status ?? "applied"]}
          </p>
          <ul className="space-y-1">
            {(card.status === "pending" ? card.lines ?? [] : card.lines ?? []).map((ln, i) => (
              <li key={i} className="flex items-start gap-2">
                {ln.ok ? <Check size={14} className="mt-0.5 shrink-0 text-a-health" /> : <AlertTriangle size={14} className="mt-0.5 shrink-0 text-tier1" />}
                <button disabled={!ln.task_id} onClick={() => ln.task_id && openTaskPage(ln.task_id)} className="text-left enabled:hover:underline">{ln.text}</button>
              </li>
            ))}
          </ul>
          {card.status === "pending" && (
            <>
              <ul className="mt-2 space-y-0.5 border-t border-line pt-2 text-xs text-muted">
                {(card.actions ?? []).map((a) => (
                  <li key={a.id} className="flex items-center gap-1">
                    <span className="flex-1">{a.label}</span>
                    <button disabled={busy} onClick={() => onRemove(a.id)} aria-label={`Remove ${a.label}`} className="rounded p-0.5 hover:bg-hover"><X size={12} /></button>
                  </li>
                ))}
              </ul>
              <div className="mt-2 flex gap-2">
                <Button size="sm" variant="primary" disabled={busy} onClick={onApply}>Apply</Button>
                <Button size="sm" variant="ghost" disabled={busy} onClick={onDiscard}>Discard</Button>
              </div>
              <div className="mt-2"><TalkMore busy={busy} onTalk={onTalk} /></div>
            </>
          )}
          {card.status === "applied" && (
            <Button size="sm" variant="ghost" className="mt-2" disabled={busy} onClick={onUndo}><Undo2 size={13} /> Undo</Button>
          )}
        </div>
      )}
      {card.kind === "which" && !card.answered && (
        <div className="flex flex-wrap gap-2">
          {(card.candidates ?? []).map((c) => (
            <Button key={`${c.kind}${c.id}`} size="sm" variant="soft" disabled={busy || c.kind !== "task"} onClick={() => onChoose("task", c.id)}
              title={c.detail}>{c.title}</Button>
          ))}
          <Button size="sm" variant="ghost" disabled={busy} onClick={() => onChoose("new")}>Something new</Button>
          <Button size="sm" variant="ghost" disabled={busy} onClick={() => onTalk("Neither. I mean ")}>Something else…</Button>
        </div>
      )}
      {(card.pipeline?.length || card.trace?.length) ? <HowItWorked card={card} /> : null}
    </div>
  );
}

const STAGE = { route: "Understood", gather: "Looked at", plan: "Planned", check: "Checked", repair: "Fixed", apply: "Applied",
  learn: "Learned", answer: "Answered", context: "Context", preview: "Previewed", "re-route": "Re-routed", hold: "Held" } as Record<string, string>;

// "How Tempus did this": the pipeline stages and which skills were read or wrote, folded by default.
function HowItWorked({ card }: { card: AssistantCard }) {
  const [open, setOpen] = useState(false);
  const total = (card.pipeline ?? []).reduce((n, p) => n + p.ms, 0);
  return (
    <div className="text-[11px] text-muted">
      <button onClick={() => setOpen(!open)} className="flex items-center gap-1 hover:text-ink">
        {open ? <ChevronDown size={12} /> : <ChevronRight size={12} />} How Tempus did this{total ? ` · ${(total / 1000).toFixed(1)} s` : ""}
      </button>
      {open && (
        <div className="mt-1 space-y-1 rounded-xl border border-line p-2">
          {(card.pipeline ?? []).map((p, i) => (
            <p key={i}><span className="font-medium text-ink">{STAGE[p.stage] ?? p.stage}</span> · {p.detail} <span className="opacity-60">({p.ms} ms)</span></p>
          ))}
          {!!card.trace?.length && (
            <p className="border-t border-line pt-1">Skills: {card.trace.map((t) => `${t.skill}${t.wrote.length ? ` (wrote: ${t.wrote.join(", ")})` : " (read)"}`).join(" · ")}</p>
          )}
        </div>
      )}
    </div>
  );
}
