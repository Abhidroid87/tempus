import { MessageSquare, Plus, RefreshCw } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import type { ActivityDay, Block, Dashboard, Ghost, Task } from "./api";
import { ApiError, api, captureKeyFromUrl, clearKey, getKey, hm, mins, pct, setKey } from "./api";
import { ChatDrawer } from "./components/ChatDrawer";
import { DayRibbon } from "./components/DayRibbon";
import { FocusCard } from "./components/FocusCard";
import { SlotsGrid } from "./components/SlotsGrid";
import { TaskForm } from "./components/TaskForm";
import { Button, Card, ErrorText, Input, TierBadge } from "./components/ui";

captureKeyFromUrl();

interface State {
  dash: Dashboard; blocks: Block[]; tasks: Record<number, Task>; activity: ActivityDay; anchorGoal: Record<number, string>;
}

export function App() {
  const [authed, setAuthed] = useState(Boolean(getKey()));
  const [s, setS] = useState<State | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [ghost, setGhost] = useState<Ghost[] | null>(null);
  const [form, setForm] = useState<{ open: boolean; taskId: number | null }>({ open: false, taskId: null });
  const [chat, setChat] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const start = new Date(); start.setHours(0, 0, 0, 0);
      const end = new Date(start); end.setDate(end.getDate() + 1);
      const q = new URLSearchParams({ start: start.toISOString(), end: end.toISOString(), include_routine: "true" });
      const [dash, blocks, tasks, activity, goals, anchors] = await Promise.all([
        api<Dashboard>("/dashboard"), api<Block[]>(`/schedule?${q}`), api<Task[]>("/tasks"),
        api<ActivityDay>("/activity/day"), api<{ id: number; slug: string }[]>("/goals"),
        api<{ id: number; goal_id: number | null }[]>("/anchors"),
      ]);
      const slugById = Object.fromEntries(goals.map((g) => [g.id, g.slug]));
      setS({
        dash, blocks, activity,
        tasks: Object.fromEntries(tasks.map((t) => [t.id, t])),
        anchorGoal: Object.fromEntries(anchors.filter((a) => a.goal_id).map((a) => [a.id, slugById[a.goal_id!]])),
      });
      setError(null);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) { clearKey(); setAuthed(false); return; }
      setError((e as Error).message);
    }
  }, []);

  // Refresh every 30 s, but only while the tab is visible: no background load.
  useEffect(() => {
    if (!authed) return;
    refresh();
    const tick = () => document.visibilityState === "visible" && refresh();
    const id = setInterval(tick, 30_000);
    document.addEventListener("visibilitychange", tick);
    return () => { clearInterval(id); document.removeEventListener("visibilitychange", tick); };
  }, [authed, refresh]);

  const tiers = useMemo(() => Object.fromEntries(Object.values(s?.tasks ?? {}).map((t) => [t.id, t.tier])), [s]);

  if (!authed) return <KeyGate onDone={() => setAuthed(true)} />;
  if (!s) return <div className="p-8 text-sm text-muted">{error ? <ErrorText error={error} /> : "Loading your day…"}</div>;
  const { dash } = s;

  return (
    <div className="mx-auto max-w-7xl space-y-4 p-4 md:p-6">
      <header className="flex flex-wrap items-center gap-4">
        <div className="mr-auto">
          <h1 className="text-2xl font-semibold">{new Date(dash.now).toLocaleDateString([], { weekday: "long", day: "numeric", month: "long" })}</h1>
          <div className="mt-1 flex items-center gap-2 text-xs text-muted">
            <div className="h-1.5 w-40 overflow-hidden rounded bg-line">
              <div className="h-full rounded bg-accent transition-all" style={{ width: pct(dash.today.progress) }} />
            </div>
            {mins(dash.today.done_min)} done of {mins(dash.today.planned_min)} planned · model {dash.model}
          </div>
        </div>
        {dash.goals.map((g) => (
          <div key={g.slug} className="rounded-lg border border-line bg-paper px-3 py-1.5 text-xs" title={g.why}>
            <p className="font-medium">{g.title}</p>
            <p className="text-muted">
              P(hit) <b className="text-ink">{pct(g.odds.p_hit_target)}</b> · rate {pct(g.odds.mean)} [{pct(g.odds.ci90[0])}–{pct(g.odds.ci90[1])}] · n={g.odds.n}
            </p>
          </div>
        ))}
        <Button onClick={refresh} variant="ghost" aria-label="Refresh"><RefreshCw size={14} /></Button>
        <Button onClick={() => setForm({ open: true, taskId: null })}><Plus size={14} /> Task</Button>
        <Button variant="primary" onClick={() => setChat(true)}><MessageSquare size={14} /> Chat</Button>
      </header>
      <ErrorText error={error} />

      <Card className="p-2">
        <DayRibbon blocks={s.blocks} tiers={tiers} activity={s.activity} ghost={ghost}
          onSelectTask={(id) => setForm({ open: true, taskId: id })} />
        {ghost && (
          <div className="flex items-center justify-between px-2 pt-1 text-xs text-muted">
            <span>Dashed lane = the plan if you lock the draft in.</span>
            <button className="underline" onClick={() => setGhost(null)}>Hide preview</button>
          </div>
        )}
      </Card>

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <FocusCard dash={dash} onChanged={refresh} onEdit={(id) => setForm({ open: true, taskId: id })} />
        </div>
        <div className="space-y-4">
          <Card>
            <p className="mb-2 text-xs font-medium uppercase tracking-wide text-muted">Up next</p>
            <ul className="space-y-1.5 text-sm">
              {dash.next.map((b) => (
                <li key={b.id} className="flex items-center gap-2">
                  <span className="w-16 shrink-0 whitespace-nowrap text-xs text-muted">{hm(b.start_at)}</span>
                  <span className="truncate">{b.title}</span>
                  {b.task_id && s.tasks[b.task_id] && <TierBadge tier={s.tasks[b.task_id].tier} />}
                </li>
              ))}
              {dash.next.length === 0 && <li className="text-muted">Nothing else planned.</li>}
            </ul>
          </Card>
          {dash.pending_strategies.length > 0 && (
            <Card>
              <p className="mb-2 text-xs font-medium uppercase tracking-wide text-muted">Plans waiting for you</p>
              <ul className="space-y-1 text-sm">
                {dash.pending_strategies.map((p) => (
                  <li key={p.id} className="flex justify-between gap-2">
                    <span className="truncate">{p.title}</span>
                    <span className="shrink-0 text-xs text-muted">{p.status.replace(/_/g, " ")}</span>
                  </li>
                ))}
              </ul>
              <p className="mt-2 text-[11px] text-muted">Continue them in Chat, or with `tempus plan --id N`.</p>
            </Card>
          )}
        </div>
      </div>

      <section>
        <h2 className="mb-2 text-sm font-semibold">Today's slots</h2>
        <SlotsGrid blocks={s.blocks} tasks={s.tasks} anchorGoal={s.anchorGoal} onChanged={refresh}
          onEdit={(id) => setForm({ open: true, taskId: id })} />
      </section>

      <TaskForm open={form.open} taskId={form.taskId} goals={dash.goals} blocks={s.blocks} tiers={tiers}
        onClose={() => setForm({ open: false, taskId: null })} onLocked={refresh} onGhost={setGhost} />
      <ChatDrawer open={chat} onClose={() => setChat(false)} onChanged={refresh} onGhost={setGhost} />
    </div>
  );
}

function KeyGate({ onDone }: { onDone: () => void }) {
  const [key, setK] = useState("");
  const [error, setError] = useState<string | null>(null);
  return (
    <div className="mx-auto mt-24 max-w-sm">
      <Card className="space-y-3">
        <h1 className="text-lg font-semibold">Tempus</h1>
        <p className="text-sm text-muted">Run <code>tempus ui</code> to open this page already signed in, or paste your API key (TEMPUS_API_KEY in .env).</p>
        <form className="space-y-2" onSubmit={async (e) => {
          e.preventDefault(); setKey(key);
          try { await api("/goals"); onDone(); } catch { clearKey(); setError("That key was rejected."); }
        }}>
          <Input type="password" value={key} onChange={(e) => setK(e.target.value)} placeholder="API key" />
          <ErrorText error={error} />
          <Button variant="primary" disabled={!key}>Open</Button>
        </form>
      </Card>
    </div>
  );
}
