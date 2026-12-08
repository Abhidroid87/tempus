import { CalendarDays, Loader2, Send, UserRound, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { ChatMsg, Option, PatternCheck, Profile, Question, TaskDraft, Verification, WaitingFor } from "../api";
import { api, hm } from "../api";
import { DayFill, type DayFillProposal } from "./DayFill";
import { VerificationPanel } from "./TaskForm";
import { Button, ErrorText, Input, cn } from "./ui";

// Chat: the local model routes your message; plans go through Draft -> Confirm -> Lock,
// single tasks come back as a verified draft. Nothing is scheduled until you press a button.
export function ChatDrawer({ open, onClose, onChanged, onGhost, interviewRequest = 0, prefill }: {
  open: boolean; onClose: () => void; onChanged: () => void; onGhost: (g: Verification["ghost"] | null) => void;
  interviewRequest?: number; prefill?: string;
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
    <aside className={cn("fixed inset-y-0 right-0 z-30 flex w-full max-w-md flex-col border-l border-line bg-paper shadow-xl transition-transform",
      open ? "translate-x-0" : "translate-x-full")} aria-hidden={!open}>
      <header className="flex items-center justify-between border-b border-line px-4 py-3">
        <div>
          <p className="font-display">Plan with Tempus</p>
          <p className="text-xs text-muted">Local model · slow by design (CPU-capped)</p>
        </div>
        <div className="flex items-center gap-1">
          <button onClick={() => setInterview(true)} className="flex items-center gap-1 rounded px-2 py-1 text-xs text-muted hover:bg-hover" title="Your profile">
            <UserRound size={14} /> {profile?.complete ? "Profile" : "Set up profile"}
          </button>
          <button onClick={onClose} className="rounded p-1 hover:bg-hover" aria-label="Close chat"><X size={18} /></button>
        </div>
      </header>
      {interview && profile && (
        <Interview profile={profile} onDone={(p) => { setProfile(p); setInterview(false); }}
          onSkip={() => { localStorage.setItem("tempus.profileSkipped", "1"); setInterview(false); }} />
      )}
      <div className={cn("flex-1 space-y-3 overflow-y-auto p-4", interview && "hidden")}>
        {msgs.length === 0 && (
          <p className="text-sm text-muted">Try: “Ship my portfolio site by Friday, evenings only” or “Call the bank tomorrow, 15 min”.</p>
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
            {m.card?.kind === "task_questions" && (
              <TaskQuestions draft={m.card.draft} goals={m.card.goals} onVerified={(r) => setMsgs((x) => [...x, ...r])} />
            )}
          </div>
        ))}
        {busy && <p className="flex items-center gap-2 text-sm text-muted"><Loader2 size={14} className="animate-spin" /> Thinking locally…</p>}
        <ErrorText error={error} />
        <div ref={end} />
      </div>
      <form className={cn("flex gap-2 border-t border-line p-3", interview && "hidden")} onSubmit={(e) => { e.preventDefault(); send(); }}>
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
function Interview({ profile, onDone, onSkip }: { profile: Profile; onDone: (p: Profile) => void; onSkip: () => void }) {
  const qs = profile.questions;
  const [i, setI] = useState(0);
  const [answers, setAnswers] = useState<Record<string, string>>(profile.answers ?? {});
  const [text, setText] = useState(profile.answers?.[qs[0].key] ?? "");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<Profile | null>(null);
  const next = async () => {
    const a = { ...answers, [qs[i].key]: text };
    setAnswers(a);
    if (i + 1 < qs.length) { setI(i + 1); setText(a[qs[i + 1].key] ?? ""); return; }
    setBusy(true);
    try { setDone(await api<Profile>("/profile", { method: "PUT", json: { answers: a } })); } finally { setBusy(false); }
  };
  if (done) {
    const sm = done.summary;
    return (
      <div className="flex-1 space-y-3 overflow-y-auto p-4 text-sm">
        <p className="rounded-lg bg-wash px-3 py-2">{sm.pending ? "Saved. I'll summarise it once the local model is running." : "Here's what I'll keep in mind when planning for you:"}</p>
        {!sm.pending && (
          <div className="space-y-1 rounded-aw border border-line p-3">
            <p>{sm.identity}</p>
            {sm.aspirations?.map((a) => <p key={a.title}>• <b>{a.title}</b>: {a.why}</p>)}
            <p className="text-muted">{sm.work_style?.replace("_", " ")} · ~{sm.preferred_block_min} min sessions · sharpest {sm.peak_hours || "?"} · available {sm.availability_text}</p>
            {sm.pitfalls?.length ? <p className="text-muted">Watch out for: {sm.pitfalls.join(", ")}</p> : null}
          </div>
        )}
        <p className="text-xs text-muted">It's also in your vault as Profile.md. Redo it any time from the Profile button.</p>
        <Button variant="primary" onClick={() => onDone(done)}>Start planning</Button>
      </div>
    );
  }
  return (
    <div className="flex flex-1 flex-col overflow-y-auto p-4">
      <div className="flex-1 space-y-3">
        <p className="max-w-[92%] rounded-lg bg-wash px-3 py-2 text-sm">Before I plan anything, let me get to know you. ({i + 1}/{qs.length})</p>
        {qs.slice(0, i).map((q) => (
          <div key={q.key} className="space-y-1.5">
            <p className="max-w-[92%] rounded-lg bg-wash px-3 py-2 text-sm">{q.question}</p>
            <p className="ml-auto max-w-[92%] whitespace-pre-wrap rounded-lg bg-ink px-3 py-2 text-sm text-paper">{answers[q.key] || "(skipped)"}</p>
          </div>
        ))}
        <p className="max-w-[92%] rounded-lg bg-wash px-3 py-2 text-sm font-medium">{qs[i].question}</p>
      </div>
      <form className="mt-3 space-y-2" onSubmit={(e) => { e.preventDefault(); next(); }}>
        <textarea autoFocus className="min-h-20 w-full rounded-aw border border-line bg-paper px-2.5 py-1.5 text-sm outline-none focus:border-accent"
          value={text} onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); next(); } }} />
        <div className="flex justify-between">
          <Button type="button" variant="ghost" onClick={onSkip}>Skip for now</Button>
          <div className="flex gap-2">
            {i > 0 && <Button type="button" onClick={() => { setI(i - 1); setText(answers[qs[i - 1].key] ?? ""); }}>Back</Button>}
            <Button variant="primary" disabled={busy}>{busy ? "Summarising…" : i + 1 < qs.length ? "Next" : "Finish"}</Button>
          </div>
        </div>
      </form>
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
