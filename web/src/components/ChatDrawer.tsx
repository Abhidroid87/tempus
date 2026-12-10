import { CalendarDays, Loader2, Plus, Send, UserRound, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { ChatMsg, Option, PatternCheck, Profile, Proposal, Question, TaskDraft, Verification, WaitingFor } from "../api";
import { api, hm } from "../api";
import { DayFill, type DayFillProposal } from "./DayFill";
import { AreaPicker } from "./AreaPicker";
import { MicButton } from "./MicButton";
import { PRIORITIES, PriorityPicker, ReminderPicker, WhenPicker } from "./TimeControls";
import { MiniTimeline, type Preview } from "./MiniTimeline";
import { areaColor } from "../lib/areas";
import { VerificationPanel } from "./TaskForm";
import { Button, ErrorText, Input, cn } from "./ui";

// Chat: a conversation. The local model asks one thing at a time, works out whether you mean a
// long-term goal, a lesson inside one, a task or a plan, then proposes it. Nothing is scheduled
// until you press a button.
export function ChatDrawer({ open, onClose, onChanged, onGhost, interviewRequest = 0, prefill, asPage }: {
  open: boolean; onClose: () => void; onChanged: () => void; onGhost: (g: Verification["ghost"] | null) => void;
  interviewRequest?: number; prefill?: string; asPage?: boolean;
}) {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [interview, setInterview] = useState(false);
  useEffect(() => {
    if (!open) return;
    api<Profile>("/profile").then((p) => {
      setProfile(p);
      if (!p.complete && !localStorage.getItem("tempus.profileSkipped")) setInterview(true);
    }).catch(() => undefined);
  }, [open]);
  useEffect(() => { if (interviewRequest) setInterview(true); }, [interviewRequest]);
  const [msgs, setMsgs] = useState<ChatMsg[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { if (prefill) setText(prefill); }, [prefill]);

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
    <aside className={asPage
      ? "mx-auto flex h-[calc(100vh-7rem)] w-full max-w-3xl flex-col overflow-hidden rounded-2xl border border-line bg-paper shadow-sm"
      : cn("fixed inset-y-0 right-0 z-30 flex w-full max-w-md flex-col border-l border-line bg-paper shadow-xl transition-transform",
        open ? "translate-x-0" : "translate-x-full")} aria-hidden={!open}>
      <header className="flex items-center justify-between border-b border-line px-4 py-3">
        <div>
          <p className="font-display text-lg">Plan with Tempus</p>
          <p className="text-xs text-muted">New plans, tasks and goals. To talk about one task, open its page.</p>
        </div>
        <div className="flex items-center gap-1">
          <button onClick={() => setInterview(true)} className="flex items-center gap-1 rounded px-2 py-1 text-xs text-muted hover:bg-hover" title="Your profile">
            <UserRound size={14} /> {profile?.complete ? "Profile" : "Set up profile"}
          </button>
          {!asPage && <button onClick={onClose} className="rounded p-1 hover:bg-hover" aria-label="Close chat"><X size={18} /></button>}
        </div>
      </header>
      {interview && profile && (
        <Interview profile={profile} onDone={(p) => { setProfile(p); setInterview(false); }}
          onSkip={() => { localStorage.setItem("tempus.profileSkipped", "1"); setInterview(false); }} />
      )}
      <div className={cn("flex-1 space-y-3 overflow-y-auto p-4", interview && "hidden")}>
        {msgs.length === 0 && (
          <p className="text-sm text-muted">Just talk: “I want to learn Spanish”, “Plan my portfolio site by Friday”, “Call the bank tomorrow”.</p>
        )}
        {msgs.map((m) => (
          <div key={m.id} className={cn("max-w-[92%] rounded-lg px-3 py-2 text-sm", m.role === "user" ? "ml-auto bg-ink text-paper" : "bg-wash")}>
            <p className="whitespace-pre-wrap">{m.content}</p>
            {m.card?.kind === "task_verification" && (
              <TaskDraftCard draft={m.card.draft} v={m.card.verification} onLocked={onChanged} onGhost={onGhost} />
            )}
            {m.card?.kind === "strategy" && <StrategyCard strategyId={m.card.strategy_id} initial={m.card.waiting_for} onChanged={onChanged} onGhost={onGhost} />}
            {m.card?.kind === "change_confirm" && (
              <ChangeCard card={m.card} onDone={(r) => { setMsgs((x) => [...x, ...r]); onChanged(); }} />
            )}
            {m.card?.kind === "proposal" && (
              <ProposalCard proposal={m.card.proposal} preview={m.card.preview} onDone={(r) => { setMsgs((x) => [...x, ...r]); onChanged(); }} />
            )}
            {m.card?.kind === "task_questions" && (
              <TaskQuestions draft={m.card.draft} goals={m.card.goals} onVerified={(r) => setMsgs((x) => [...x, ...r])} />
            )}
          </div>
        ))}
        {busy && <div className="ai-aura max-w-[92%] rounded-lg px-3 py-2 text-sm text-muted">Thinking it through locally…</div>}
        <ErrorText error={error} />
        <div ref={end} />
      </div>
      <form className={cn("flex gap-2 border-t border-line p-3", interview && "hidden")} onSubmit={(e) => { e.preventDefault(); send(); }}>
        <MicButton onText={setText} />
        <Input value={text} onChange={(e) => setText(e.target.value)} placeholder="Say or type what you want to plan…" disabled={busy} />
        <Button variant="primary" disabled={busy || !text.trim()} aria-label="Send"><Send size={14} /></Button>
      </form>
    </aside>
  );
}

function TaskDraftCard({ draft, v, onLocked, onGhost }: {
  draft: Record<string, unknown>; v: Verification; onLocked: () => void; onGhost: (g: Verification["ghost"] | null) => void;
}) {
  const [state, setState] = useState<"draft" | "locked" | "error">("draft");
  const [fill, setFill] = useState<DayFillProposal | null>(null);
  return (
    <div className="mt-2 space-y-2">
      <VerificationPanel v={v} />
      {state === "draft" && (
        <div className="flex gap-2">
          <Button variant="ghost" onClick={() => onGhost(v.ghost)}>Preview on timeline</Button>
          <Button variant="primary" disabled={!v.lockable}
            onClick={() => api<{ day_fill?: DayFillProposal }>("/tasks?propose_fill=true", { json: draft })
              .then((r) => { setState("locked"); setFill(r.day_fill ?? null); onGhost(null); onLocked(); }).catch(() => setState("error"))}>
            Lock in
          </Button>
        </div>
      )}
      {state === "locked" && <p className="text-xs text-muted">Locked and scheduled.</p>}
      {state === "locked" && fill && <DayFill proposal={fill} onDone={onLocked} compact />}
      {state === "error" && <p className="text-xs text-tier1">Couldn't lock it; the plan may have changed. Ask again.</p>}
    </div>
  );
}

function StrategyCard({ strategyId, initial, onChanged, onGhost }: {
  strategyId: number; initial: WaitingFor | null; onChanged: () => void; onGhost: (g: Verification["ghost"] | null) => void;
}) {
  const [waiting, setWaiting] = useState<WaitingFor | null>(initial);
  const [fill, setFill] = useState<DayFillProposal | null>(null);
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
      const r = await api<{ strategy: { status: string }; waiting_for: WaitingFor | null; result?: { day_fill?: DayFillProposal } }>(`/strategies/${strategyId}/${path}`, { json: body });
      setStatus(r.strategy.status); setWaiting(r.waiting_for); setFill(r.result?.day_fill ?? null);
      if (r.strategy.status === "locked") onChanged();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (status === "locked") return (
    <div><p className="mt-2 text-xs font-medium">Locked into your schedule ✓</p>{fill && <DayFill proposal={fill} onDone={onChanged} compact />}</div>
  );
  if (status === "rejected") return <p className="mt-2 text-xs text-muted">Rejected; nothing was scheduled.</p>;
  if (!waiting) return null;
  return (
    <div className="mt-2 space-y-2">
      {waiting.kind === "questions" && waiting.questions && (
        <Questions draft={waiting.draft} questions={waiting.questions} busy={busy} onSubmit={(answers) => step("answer", { answers })} />
      )}
      {waiting.kind === "options" && waiting.options && (
        <Options options={waiting.options} busy={busy} onGhost={onGhost}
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

function Options({ options, busy, onChoose, onReject, onGhost }: {
  options: Option[]; busy: boolean; onChoose: (k: string) => void; onReject: () => void; onGhost: (g: Verification["ghost"] | null) => void;
}) {
  return (
    <div className="space-y-2">
      {options.map((o) => (
        <div key={o.key} className={cn("rounded-aw border bg-paper p-2", o.recommended ? "border-accent" : "border-line")}>
          <p className="text-xs font-semibold">Option {o.key}: {o.label}{o.recommended && " · matches your mode"}</p>
          <p className="mt-0.5 text-xs text-muted">{o.tradeoff}</p>
          {o.preview && o.preview.length > 0 && <PlaysOut preview={o.preview} />}
          <div className="mt-1.5 flex gap-2">
            <Button disabled={busy} onClick={() => onChoose(o.key)}>Lock {o.key}</Button>
            {o.preview?.length ? (
              <Button variant="ghost" onClick={() => onGhost(o.preview!.map((p) => ({ ...p, task_id: null, anchor_id: null, draft: true })))}>Show on timeline</Button>
            ) : null}
          </div>
        </div>
      ))}
      <Button variant="ghost" disabled={busy} onClick={onReject}>Reject: don't schedule</Button>
    </div>
  );
}

// "See how it plays out": the solver's real blocks for this option, grouped by day.
function PlaysOut({ preview }: { preview: NonNullable<Option["preview"]> }) {
  const days = preview.reduce<Record<string, typeof preview>>((m, p) => {
    const d = new Date(p.start_at).toLocaleDateString([], { weekday: "short", day: "numeric", month: "short" });
    (m[d] ??= []).push(p);
    return m;
  }, {});
  return (
    <details className="mt-1.5 text-xs">
      <summary className="flex cursor-pointer items-center gap-1 text-accent"><CalendarDays size={12} /> See how it plays out</summary>
      <ul className="mt-1 space-y-1">
        {Object.entries(days).map(([d, ps]) => (
          <li key={d}><span className="font-medium">{d}</span>
            <ul className="ml-3 text-muted">{ps.map((p, i) => <li key={i}>{hm(p.start_at)}–{hm(p.end_at)} · {p.title}</li>)}</ul>
          </li>
        ))}
      </ul>
    </details>
  );
}

// Quick tasks: the model guessed; you confirm in plain answers before the PC model checks impact.
function TaskQuestions({ draft, goals, onVerified }: { draft: TaskDraft; goals: string[]; onVerified: (m: ChatMsg[]) => void }) {
  const toLocal = (iso: string | null) => (iso ? new Date(new Date(iso).getTime() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 16) : "");
  const [d, setD] = useState({ ...draft, deadline: toLocal(draft.deadline), time_windows: draft.time_windows ?? "any", hard: draft.tier === 1 });
  const [state, setState] = useState<"ask" | "busy" | "sent">("ask");
  const [error, setError] = useState<string | null>(null);
  const field = "mt-1 w-full rounded-aw border border-line bg-paper px-2 py-1";
  if (state === "sent") return <p className="mt-2 text-xs text-muted">Answers sent ✓</p>;
  return (
    <form className="mt-2 space-y-2 text-xs" onSubmit={async (e) => {
      e.preventDefault(); setState("busy"); setError(null);
      const deadline = d.deadline ? new Date(d.deadline).toISOString() : null;
      try {
        const r = await api<ChatMsg[]>("/chat/task", { json: { draft: {
          title: d.title, estimate_min: Number(d.estimate_min), tier: deadline && d.hard ? 1 : 2, deadline,
          cognitive_demand: d.cognitive_demand, time_windows: d.time_windows || "any", goal_slug: d.goal_slug || null, why: d.why } } });
        setState("sent"); onVerified(r);
      } catch (err) { setError((err as Error).message); setState("ask"); }
    }}>
      <label className="block"><span className="font-medium">What exactly is the task?</span><input className={field} value={d.title} onChange={(e) => setD({ ...d, title: e.target.value })} /></label>
      <label className="block"><span className="font-medium">How many focused minutes will it really take?</span><input type="number" min={5} step={5} className={field} value={d.estimate_min} onChange={(e) => setD({ ...d, estimate_min: Number(e.target.value) })} /></label>
      <label className="block"><span className="font-medium">Is there a deadline?</span><input type="datetime-local" className={field} value={d.deadline} onChange={(e) => setD({ ...d, deadline: e.target.value })} /></label>
      {d.deadline && <label className="flex items-center gap-2"><input type="checkbox" checked={d.hard} onChange={(e) => setD({ ...d, hard: e.target.checked })} /> Missing it has real consequences (Tier 1)</label>}
      <label className="block"><span className="font-medium">When can you work on it?</span><input className={field} value={d.time_windows} onChange={(e) => setD({ ...d, time_windows: e.target.value })} placeholder="Mon-Fri 18:00-21:00, or any" /></label>
      <label className="block"><span className="font-medium">Does it need a fresh mind?</span>
        <select className={field} value={d.cognitive_demand} onChange={(e) => setD({ ...d, cognitive_demand: e.target.value as TaskDraft["cognitive_demand"] })}>
          <option value="fresh_mind">Yes, deep thinking</option><option value="free_time">No, routine work</option>
        </select></label>
      <label className="block"><span className="font-medium">Which long-term goal does it serve?</span>
        <select className={field} value={d.goal_slug ?? ""} onChange={(e) => setD({ ...d, goal_slug: e.target.value || null })}>
          <option value="">None</option>{goals.map((g) => <option key={g} value={g}>{g}</option>)}
        </select></label>
      <label className="block"><span className="font-medium">Why does it matter?</span><input className={field} value={d.why} onChange={(e) => setD({ ...d, why: e.target.value })} /></label>
      <ErrorText error={error} />
      <Button variant="primary" disabled={state === "busy" || !d.title}>{state === "busy" ? "Checking with the PC model…" : "Check impact"}</Button>
    </form>
  );
}

// Onboarding interview: one question at a time, like a conversation; answers stay in your words.
type Turn = { q: string; a: string };

// Adaptive interview: the model picks each next question from what you just said, one at a time,
// and stops when it knows enough. "Start over" wipes the old profile first.
export function Interview({ profile, onDone, onSkip }: { profile: Profile; onDone: (p: Profile) => void; onSkip: () => void }) {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [q, setQ] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<Profile | null>(null);
  const [started, setStarted] = useState(!profile.complete);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { void end.current?.scrollIntoView({ behavior: "smooth" }); }, [turns, q, busy]);

  const step = async (t: Turn[], finish = false) => {
    setBusy(true); setError(null);
    try {
      const r = await api<{ question: string; done: boolean; summary?: Profile["summary"] }>("/profile/interview", { json: { transcript: t, finish } });
      if (r.done) {
        if (!t.length) { onSkip(); return; }
        setDone(await api<Profile>("/profile"));
      } else setQ(r.question);
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  const begin = async (reset: boolean) => {
    if (reset) await api("/profile/reset", { method: "POST" });
    setStarted(true); setTurns([]); void step([]);
  };
  useEffect(() => { if (started && q === null && !turns.length) void step([]); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const answer = () => {
    if (!q || !text.trim()) return;
    const t = [...turns, { q, a: text.trim() }];
    setTurns(t); setText(""); setQ(null); void step(t);
  };

  if (!started) {
    const sm = profile.summary;
    return (
      <div className="flex-1 space-y-3 overflow-y-auto p-4 text-sm">
        <p className="rounded-lg bg-wash px-3 py-2">This is what I currently plan around:</p>
        <div className="space-y-1 rounded-aw border border-line p-3">
          <p>{sm.identity}</p>
          {sm.aspirations?.map((a) => <p key={a.title}>• <b>{a.title}</b>: {a.why}</p>)}
          <p className="text-muted">available {sm.availability_text || "?"} · sharpest {sm.peak_hours || "?"}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button variant="primary" onClick={() => begin(true)}>Start over (forget this)</Button>
          <Button onClick={() => begin(false)}>Tell you more</Button>
          <Button variant="ghost" onClick={onSkip}>Close</Button>
        </div>
      </div>
    );
  }
  if (done) {
    const sm = done.summary;
    return (
      <div className="flex-1 space-y-3 overflow-y-auto p-4 text-sm">
        <p className="rounded-lg bg-wash px-3 py-2">{sm.pending ? "Saved. I'll summarise it once the local model is running." : "Got it. Here's what I'll plan around:"}</p>
        {!sm.pending && (
          <div className="space-y-1 rounded-aw border border-line p-3">
            <p>{sm.identity}</p>
            {sm.aspirations?.map((a) => <p key={a.title}>• <b>{a.title}</b>: {a.why}</p>)}
            <p className="text-muted">{sm.work_style?.replace("_", " ")} · ~{sm.preferred_block_min} min sessions · sharpest {sm.peak_hours || "?"} · available {sm.availability_text}</p>
            {sm.pitfalls?.length ? <p className="text-muted">Watch out for: {sm.pitfalls.join(", ")}</p> : null}
          </div>
        )}
        <Button variant="primary" onClick={() => onDone(done)}>Start planning</Button>
      </div>
    );
  }
  return (
    <div className="flex flex-1 flex-col overflow-y-auto p-4">
      <div className="flex-1 space-y-3">
        <p className="max-w-[92%] rounded-lg bg-wash px-3 py-2 text-sm text-muted">Let's get to know each other. Answer in your own words; I'll ask about whatever matters next.</p>
        {turns.map((t, i) => (
          <div key={i} className="space-y-1.5">
            <p className="max-w-[92%] rounded-lg bg-wash px-3 py-2 text-sm">{t.q}</p>
            <p className="ml-auto max-w-[92%] whitespace-pre-wrap rounded-lg bg-ink px-3 py-2 text-sm text-paper">{t.a}</p>
          </div>
        ))}
        {q && <p className="max-w-[92%] rounded-lg bg-wash px-3 py-2 text-sm font-medium">{q}</p>}
        {busy && <p className="flex items-center gap-2 text-sm text-muted"><Loader2 size={14} className="animate-spin" /> Thinking about what to ask…</p>}
        <ErrorText error={error} />
        <div ref={end} />
      </div>
      <form className="mt-3 space-y-2" onSubmit={(e) => { e.preventDefault(); answer(); }}>
        <textarea autoFocus className="min-h-20 w-full rounded-aw border border-line bg-paper px-2.5 py-1.5 text-sm outline-none focus:border-accent"
          value={text} onChange={(e) => setText(e.target.value)} disabled={busy || !q}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); answer(); } }} />
        <div className="flex justify-between">
          <Button type="button" variant="ghost" onClick={onSkip}>Later</Button>
          <div className="flex gap-2">
            {turns.length >= 2 && <Button type="button" disabled={busy} onClick={() => step(turns, true)}>That's enough, summarise</Button>}
            <Button variant="primary" disabled={busy || !q || !text.trim()}>Answer</Button>
          </div>
        </div>
      </form>
    </div>
  );
}

// The draft you and Tempus agree on: every field editable, steps you can re-cut, a live "where it lands"
// strip. Nothing exists until you press Create.
function ProposalCard({ proposal, preview, onDone }: { proposal: Proposal; preview?: Preview | null; onDone: (r: ChatMsg[]) => void }) {
  const [p, setP] = useState<Proposal>(proposal);
  const [pv, setPv] = useState<Preview | null | undefined>(preview);
  const [state, setState] = useState<"open" | "busy" | "done">("open");
  const [recut, setRecut] = useState<string | null>(null);
  const [newStep, setNewStep] = useState("");
  const label = { goal: "Long-term goal", goal_item: "Lesson inside a goal", task: "Task", plan: "Plan" }[p.kind];
  const editable = p.kind === "task" || p.kind === "goal_item";
  const steps = p.steps ?? [];
  const set = (patch: Partial<Proposal>, refresh = false) => {
    const next = { ...p, ...patch };
    setP(next);
    if (refresh) void api<{ preview: Preview | null }>("/chat/draft/preview", { json: { proposal: next } }).then((r) => setPv(r.preview)).catch(() => undefined);
  };
  const go = (accept: boolean) => {
    setState("busy");
    api<ChatMsg[]>("/chat/proposal", { json: { proposal: p, accept } }).then((r) => { setState("done"); onDone(r); }).catch(() => setState("open"));
  };
  const cut = (g: "coarse" | "normal" | "fine") => {
    setRecut(g);
    api<{ steps: string[] }>("/chat/draft/steps", { json: { proposal: p, granularity: g } }).then((r) => set({ steps: r.steps })).finally(() => setRecut(null));
  };
  const c = areaColor(p.area);
  return (
    <div className="rise mt-2 space-y-2.5 rounded-2xl border border-line bg-paper p-3 text-ink shadow-sm" style={{ boxShadow: `inset 3px 0 0 ${c}` }}>
      <div className="flex items-center justify-between gap-2">
        <p className="text-[11px] font-medium uppercase tracking-wide text-muted">{label} · draft</p>
        <AreaPicker area={p.area} onChange={(area) => set({ area })} />
      </div>
      {state === "done" ? <p className="font-medium">{p.title}</p> : (
        <Input value={p.title} onChange={(e) => set({ title: e.target.value })} className="font-medium" aria-label="Title" />
      )}
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
        {p.kind === "task" && state !== "done" && (
          <label className="flex items-center gap-1.5">Time
            <Input type="number" min={5} step={5} value={p.minutes ?? 30} className="h-8 w-20" onChange={(e) => set({ minutes: Number(e.target.value) })}
              onBlur={() => set({}, true)} /> min
          </label>
        )}
        {p.kind === "task" && state !== "done" && (
          <label className="flex items-center gap-1.5">by
            <Input type="date" value={p.deadline ?? ""} className="h-8 w-40" onChange={(e) => set({ deadline: e.target.value || null }, true)} />
          </label>
        )}
        {p.kind === "goal" && <span>{p.schedule_text}</span>}
        {p.kind === "goal_item" && <span>in every {p.goal_title} slot</span>}
        {p.kind !== "goal" && p.time_windows && p.time_windows !== "any" && <span>· {p.time_windows}</span>}
      </div>
      {p.kind === "task" && state !== "done" && (
        <div className="space-y-2 rounded-xl bg-wash/60 p-2.5">
          <WhenPicker startAt={p.start_at} fixed={!!p.fixed} onChange={(v) => set({ ...v, remind_min: v.fixed && p.remind_min == null ? 10 : p.remind_min }, true)} />
          <div className="flex flex-wrap items-center gap-3">
            <PriorityPicker value={PRIORITIES.find((x) => x.key === (p.priority ?? "normal"))!.value}
              onChange={(v) => set({ priority: PRIORITIES.find((x) => x.value === v)!.key })} />
            <ReminderPicker minutes={p.remind_min} alarm={!!p.alarm} onChange={(v) => set(v)} />
          </div>
        </div>
      )}
      {p.kind === "task" && state === "done" && p.start_at && (
        <p className="text-xs text-muted">{p.fixed ? "📌 Fixed at" : "Starts"} {p.start_at.replace("T", " ")}</p>
      )}
      {p.estimate_hint && <p className="rounded-lg bg-wash px-2.5 py-1.5 text-xs">💡 {p.estimate_hint}</p>}
      {p.why && <p className="text-xs"><span className="text-muted">Why:</span> {p.why}</p>}
      {editable && (
        <div className="space-y-1.5">
          <div className="flex items-center justify-between">
            <p className="text-xs font-medium">Steps we agree on</p>
            {state !== "done" && (
              <div className="flex rounded-lg bg-wash p-0.5 text-[11px]">
                {(["coarse", "normal", "fine"] as const).map((g) => (
                  <button key={g} onClick={() => cut(g)} disabled={!!recut}
                    className={cn("rounded-md px-2 py-0.5 capitalize", recut === g ? "bg-paper shadow-sm" : "text-muted hover:text-ink")}>{recut === g ? "…" : g}</button>
                ))}
              </div>
            )}
          </div>
          <ol className="space-y-1">
            {steps.map((st, i) => (
              <li key={i} className="group flex items-center gap-2 text-sm">
                <span className="grid h-5 w-5 shrink-0 place-items-center rounded-full text-[10px] font-semibold text-white" style={{ background: c }}>{i + 1}</span>
                {state === "done" ? <span>{st}</span> : (
                  <input value={st} onChange={(e) => set({ steps: steps.map((x, j) => (j === i ? e.target.value : x)) })}
                    className="flex-1 rounded-md border border-transparent bg-transparent px-1 py-0.5 outline-none hover:border-line focus:border-accent" />
                )}
                {state !== "done" && <button className="invisible text-muted group-hover:visible" aria-label="Remove step" onClick={() => set({ steps: steps.filter((_, j) => j !== i) })}><X size={13} /></button>}
              </li>
            ))}
          </ol>
          {state !== "done" && (
            <form className="flex items-center gap-2" onSubmit={(e) => { e.preventDefault(); if (newStep.trim()) { set({ steps: [...steps, newStep.trim()] }); setNewStep(""); } }}>
              <span className="grid h-5 w-5 shrink-0 place-items-center rounded-full border border-dashed border-line text-muted"><Plus size={11} /></span>
              <input value={newStep} onChange={(e) => setNewStep(e.target.value)} placeholder="Add a step"
                className="flex-1 bg-transparent px-1 py-0.5 text-sm outline-none" />
            </form>
          )}
        </div>
      )}
      {pv && <MiniTimeline preview={pv} area={p.area} />}
      {state !== "done" && (
        <div className="flex gap-2 pt-1">
          <Button variant="primary" disabled={state === "busy" || !p.title.trim()} onClick={() => go(true)}>{state === "busy" ? "Creating…" : "Create"}</Button>
          <Button variant="ghost" disabled={state === "busy"} onClick={() => go(false)}>Discard</Button>
        </div>
      )}
    </div>
  );
}

// Remove / postpone: pick the right item, say why (kept on the task for the planner to learn), confirm.
type ChangeCardT = Extract<NonNullable<ChatMsg["card"]>, { kind: "change_confirm" }>;
function ChangeCard({ card, onDone }: { card: ChangeCardT; onDone: (m: ChatMsg[]) => void }) {
  const [pick, setPick] = useState(`${card.candidates[0]?.kind}:${card.candidates[0]?.id}`);
  const [reason, setReason] = useState("");
  const [note, setNote] = useState("");
  const [until, setUntil] = useState(card.until);
  const [state, setState] = useState<"ask" | "busy" | "done">("ask");
  const [error, setError] = useState<string | null>(null);
  if (state === "done") return <p className="mt-2 text-xs text-muted">Done ✓</p>;
  const [kind, id] = pick.split(":");
  const chosen = card.candidates.find((c) => `${c.kind}:${c.id}` === pick);
  const chk = chosen?.check;
  const alt = async (key: string) => {
    setState("busy"); setError(null);
    try {
      const r = await api<ChatMsg[]>("/chat/alternative", { json: { action: card.action, task_id: Number(id), key, reason: reason || note } });
      setState("done"); onDone(r);
    } catch (e) { setError((e as Error).message); setState("ask"); }
  };
  return (
    <div className="mt-2 space-y-2 text-xs">
      <div className="space-y-1">
        {card.candidates.map((c) => (
          <label key={`${c.kind}:${c.id}`} className={cn("flex cursor-pointer items-start gap-2 rounded-aw border bg-paper p-2", pick === `${c.kind}:${c.id}` ? "border-accent" : "border-line")}>
            <input type="radio" name="change-target" checked={pick === `${c.kind}:${c.id}`} onChange={() => setPick(`${c.kind}:${c.id}`)} className="mt-0.5" />
            <span><b>{c.title}</b><br /><span className="text-muted">{c.detail}</span></span>
          </label>
        ))}
      </div>
      {chk && chk.insights.length > 0 && <TrackRecord check={chk} />}
      <p className="font-medium">{card.action === "drop" ? "Why don't you want to do it?" : "Why push it back?"}</p>
      <div className="flex flex-wrap gap-1">
        {card.reasons.map((r) => (
          <button key={r} type="button" onClick={() => setReason(r)} className={cn("rounded-aw border px-2 py-1", reason === r ? "border-ink bg-ink text-paper" : "border-line bg-paper hover:bg-hover")}>{r}</button>
        ))}
      </div>
      <input className="w-full rounded-aw border border-line bg-paper px-2 py-1" placeholder="In your own words (optional)" value={note} onChange={(e) => setNote(e.target.value)} />
      {card.action === "defer" && (
        <label className="block">Until <input type="date" className="ml-1 rounded-aw border border-line bg-paper px-2 py-0.5" value={until} onChange={(e) => setUntil(e.target.value)} />
          <span className="ml-1 text-muted">(blank = tomorrow)</span></label>
      )}
      {chk && chk.alternatives.length > 0 && (
        <div className="space-y-1">
          <p className="font-medium">{chk.pattern ? "Instead, would one of these work better?" : "Or keep it in a lighter form:"}</p>
          {chk.alternatives.map((a) => (
            <button key={a.key} type="button" disabled={state === "busy"} onClick={() => alt(a.key)}
              className="block w-full rounded-aw border border-accent/40 bg-paper p-2 text-left hover:border-accent">
              <span className="font-medium text-accent">{a.label}</span><br /><span className="text-muted">{a.detail}</span>
            </button>
          ))}
        </div>
      )}
      <ErrorText error={error} />
      <Button variant={card.action === "drop" ? "danger" : "primary"} disabled={!reason && !note || state === "busy"} onClick={async () => {
        setState("busy"); setError(null);
        try {
          const r = await api<ChatMsg[]>("/chat/change", { json: { action: card.action, kind, id: Number(id), reason: reason || note, note: reason ? note : "", until } });
          setState("done"); onDone(r);
        } catch (e) { setError((e as Error).message); setState("ask"); }
      }}>{card.action === "drop" ? (chk?.pattern ? "Remove anyway" : "Remove it") : (chk?.pattern ? "Postpone anyway" : "Postpone it")}</Button>
    </div>
  );
}

// Your history with this task, read back before it changes (shared with the pause dialog).
export function TrackRecord({ check }: { check: PatternCheck }) {
  return (
    <div className={cn("space-y-1 rounded-aw border p-2", check.pattern ? "border-goal/60 bg-goal/10" : "border-line bg-wash")}>
      <p className="font-medium">{check.pattern ? "⚠ This keeps happening. Are you sure?" : "Your track record"}</p>
      <ul className="list-disc space-y-0.5 pl-4">{check.insights.map((i) => <li key={i}>{i}</li>)}</ul>
      {check.advice && <p className="italic">“{check.advice}”</p>}
    </div>
  );
}
