import { Archive, ArrowUpRight, CalendarDays, ListTodo, MessageCircle, Plus, Sparkles, Target, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import type { ChatSessionInfo, FocusKind, FocusOptions } from "../api";
import { api, hm } from "../api";
import { AssistantChat } from "../components/AssistantChat";
import { Card, ErrorText, cn } from "../components/ui";
import { KIND, openFocus } from "../lib/chatKind";

const LAST = "tempus.chatSession";
const ICON: Record<FocusKind, typeof MessageCircle> = {
  general: MessageCircle, task: ListTodo, goal: Target, plan: Sparkles, day: CalendarDays, new_task: Plus,
};
const STARTERS: Partial<Record<FocusKind, string[]>> = {
  day: ["Plan my day from 9 with breaks", "What slots do I have free?", "Fill the rest of my free time"],
  new_task: ["Write the project report, about 2 hours, tomorrow morning"],
  general: ["What's on today?", "What slots do I have free?", "Clean up my timeline"],
};

// Chat as conversations: each one is about something (a scheduled task, a goal, today's plan, a new
// task), so the assistant always knows the context. History on the left, newest first.
export function ChatView({ onChanged, prefill }: { onChanged: () => void; prefill?: string }) {
  const [sessions, setSessions] = useState<ChatSessionInfo[]>([]);
  const [active, setActive] = useState<number | null>(() => { try { return Number(localStorage.getItem(LAST)) || null; } catch { return null; } });
  const [picking, setPicking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<number | null>(null);

  const reload = useCallback(() => api<ChatSessionInfo[]>("/chat/sessions").then((s) => {
    setSessions(s);
    setActive((a) => (a && s.some((x) => x.id === a) ? a : s[0]?.id ?? null));
    if (!s.length) setPicking(true);
  }).catch((e) => setError(e.message)), []);
  useEffect(() => { void reload(); }, [reload]);
  useEffect(() => { if (active) try { localStorage.setItem(LAST, String(active)); } catch { /* ignore */ } }, [active]);
  useEffect(() => { if (prefill) setPicking(true); }, [prefill]);

  const start = async (focus_kind: FocusKind, focus_id?: number) => {
    setError(null);
    try {
      const s = await api<ChatSessionInfo>("/chat/sessions", { json: { focus_kind, focus_id } });
      setPicking(false); setActive(s.id); void reload();
    } catch (e) { setError((e as Error).message); }
  };
  const archive = async (id: number) => {
    await api(`/chat/sessions/${id}`, { method: "PATCH", json: { status: "archived" } });
    if (active === id) setActive(null);
    void reload();
  };
  const remove = async (id: number) => {
    setDeleting(null);
    try { await api(`/chat/sessions/${id}`, { method: "DELETE" }); } catch (e) { setError((e as Error).message); }
    if (active === id) setActive(null);
    void reload();
  };
  const current = sessions.find((s) => s.id === active);

  return (
    <div className="grid gap-4 lg:h-[calc(100dvh-7rem)] lg:grid-cols-[minmax(220px,280px)_minmax(0,1fr)]">
      <Card className="flex max-h-64 min-h-0 flex-col p-0 lg:max-h-none">
        <button onClick={() => setPicking(true)} className="m-3 flex items-center justify-center gap-1.5 rounded-xl bg-accent px-3 py-2 text-sm font-medium text-on-accent hover:opacity-90">
          <Plus size={15} /> New chat
        </button>
        <div className="flex-1 space-y-0.5 overflow-y-auto px-2 pb-2">
          {sessions.map((s) => {
            const Icon = ICON[s.focus_kind] ?? MessageCircle;
            const kind = KIND[s.focus_kind] ?? KIND.general;
            const link = openFocus(s);
            if (deleting === s.id) return (
              <div key={s.id} className="flex items-center gap-2 rounded-xl bg-s-missed/10 px-2.5 py-2 text-sm">
                <span className="min-w-0 flex-1 truncate">Delete “{s.title}”?</span>
                <button onClick={() => void remove(s.id)} className="rounded-lg bg-s-missed px-2 py-0.5 text-xs font-medium text-white">Delete</button>
                <button onClick={() => setDeleting(null)} className="rounded-lg px-2 py-0.5 text-xs text-muted hover:bg-hover">Keep</button>
              </div>
            );
            return (
              <div key={s.id} className={cn("group flex items-center gap-2 rounded-xl px-2.5 py-2 text-sm", s.id === active && !picking ? "bg-accent-soft" : "hover:bg-hover")}>
                <button className="flex min-w-0 flex-1 items-center gap-2 text-left" onClick={() => { setActive(s.id); setPicking(false); }}>
                  <Icon size={14} className="shrink-0 text-muted" />
                  <span className="min-w-0 flex-1">
                    <span className="flex items-center gap-1.5">
                      <span className={cn("shrink-0 rounded px-1.5 text-[10px] font-medium uppercase tracking-wide", kind.cls)}>{kind.label}</span>
                      <span className="truncate">{s.title}</span>
                    </span>
                    <span className="block truncate text-[11px] text-muted">{s.focus_label}{s.pending ? ` · ${s.pending} waiting` : ""} · {hm(s.updated_at)}</span>
                  </span>
                </button>
                {link && (
                  <button onClick={link.go} title={link.label} aria-label={link.label} className="rounded p-1 text-muted hover:bg-paper hover:text-ink"><ArrowUpRight size={14} /></button>
                )}
                {s.focus_kind === "general" && (
                  <button onClick={() => setDeleting(s.id)} aria-label="Delete chat" title="Delete chat" className="rounded p-1 text-muted opacity-0 hover:bg-paper hover:text-s-missed group-hover:opacity-100"><Trash2 size={13} /></button>
                )}
                <button onClick={() => void archive(s.id)} aria-label="Archive chat" className="rounded p-1 text-muted opacity-0 hover:bg-paper group-hover:opacity-100"><Archive size={13} /></button>
              </div>
            );
          })}
        </div>
      </Card>
      <Card className="flex h-[75dvh] min-h-0 flex-col p-0 lg:h-auto">
        <ErrorText error={error} />
        {picking || !current ? <StartPicker onStart={start} /> : (
          <AssistantChat key={current.id} sessionId={current.id} onChanged={() => { onChanged(); void reload(); }}
            starters={STARTERS[current.focus_kind]} prefill={prefill} className="h-full" />
        )}
      </Card>
    </div>
  );
}

// What is this chat about? Picking first means the assistant never has to guess.
function StartPicker({ onStart }: { onStart: (k: FocusKind, id?: number) => void }) {
  const [o, setO] = useState<FocusOptions | null>(null);
  useEffect(() => { api<FocusOptions>("/chat/focus-options").then(setO).catch(() => undefined); }, []);
  const big = (k: FocusKind, label: string, hint: string) => {
    const Icon = ICON[k];
    return (
      <button onClick={() => onStart(k)} className="tile flex items-start gap-3 p-4 text-left transition hover:-translate-y-0.5">
        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-accent-soft text-accent"><Icon size={17} /></span>
        <span><span className="block font-medium">{label}</span><span className="block text-xs text-muted">{hint}</span></span>
      </button>
    );
  };
  return (
    <div className="space-y-5 overflow-y-auto p-5">
      <h2 className="text-lg font-semibold">What do you want to talk about?</h2>
      <div className="grid gap-3 sm:grid-cols-3">
        {big("day", "Plan my day", "Lay out today with breaks")}
        {big("new_task", "New task", "Add something and schedule it")}
        {big("general", "Just chat", "Questions, cleanup, anything")}
      </div>
      {!!o?.tasks.length && (
        <section>
          <p className="mb-2 text-xs font-medium uppercase tracking-wide text-muted">A scheduled task</p>
          <div className="grid gap-2 sm:grid-cols-2">
            {o.tasks.map((t) => (
              <button key={t.id} onClick={() => onStart("task", t.id)} className="rounded-xl border border-line px-3 py-2 text-left text-sm hover:bg-hover">
                <span className="block truncate">{t.title}</span>
                <span className="block text-xs text-muted">
                  {t.next_at ? new Date(t.next_at).toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" }) : "not scheduled"} · {t.minutes} min
                </span>
              </button>
            ))}
          </div>
        </section>
      )}
      {!!o?.goals.length && (
        <section>
          <p className="mb-2 text-xs font-medium uppercase tracking-wide text-muted">A goal</p>
          <div className="flex flex-wrap gap-2">
            {o.goals.map((g) => (
              <button key={g.id} onClick={() => onStart("goal", g.id)} className="rounded-full border border-line px-3 py-1.5 text-sm hover:bg-hover">{g.title}</button>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
