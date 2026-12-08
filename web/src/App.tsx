import { MessageSquare, Plus } from "lucide-react";
import { Suspense, lazy, useCallback, useEffect, useMemo, useState } from "react";
import type { Dashboard, Ghost, Task, TaskDetail } from "./api";
import { ApiError, api, captureKeyFromUrl, clearKey, getKey, pct, setKey } from "./api";
import { ChatDrawer } from "./components/ChatDrawer";
import { CommandPalette, type PaletteAction } from "./components/CommandPalette";
import { DayFillDialog } from "./components/DayFill";
import { DriftNudge } from "./components/DriftNudge";
import { CompleteDialog, PauseDialog } from "./components/FocusCard";
import { FocusMode } from "./components/FocusMode";
import { FreeTimePrompt } from "./components/FreeTimePrompt";
import { ReviewDialog } from "./components/ReviewDialog";
import { Sidebar } from "./components/Sidebar";
import { TaskForm } from "./components/TaskForm";
import { Button, Card, ErrorText, Input } from "./components/ui";
import { VIEWS, go, isoDay, openTaskPage, useRoute } from "./lib/router";
import { AiBell } from "./components/AiBell";
import { TaskPage } from "./views/TaskPage";
import { TasksView } from "./views/TasksView";
import { GoalPage } from "./views/GoalPage";
import { applyTheme, cycleTheme } from "./lib/theme";
import { CalendarView } from "./views/CalendarView";
import { PlansView } from "./views/PlansView";
import { TodayView } from "./views/TodayView";

// Heavy views (uPlot) load only when opened, so Today stays light.
const AnalyticsView = lazy(() => import("./views/AnalyticsView").then((m) => ({ default: m.AnalyticsView })));
const GoalsFinanceView = lazy(() => import("./views/GoalsFinanceView").then((m) => ({ default: m.GoalsFinanceView })));
const MemoryView = lazy(() => import("./views/MemoryView").then((m) => ({ default: m.MemoryView })));

captureKeyFromUrl();
applyTheme();

export function App() {
  const [authed, setAuthed] = useState(Boolean(getKey()));
  const { view, day, taskId, goalSlug } = useRoute();
  const [dash, setDash] = useState<Dashboard | null>(null);
  const [tasks, setTasks] = useState<Record<number, Task>>({});
  const [anchorGoal, setAnchorGoal] = useState<Record<number, string>>({});
  const [version, setVersion] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [ghost, setGhost] = useState<Ghost[] | null>(null);
  const [form, setForm] = useState<{ open: boolean; taskId: number | null }>({ open: false, taskId: null });
  const [review, setReview] = useState(false);
  const [focus, setFocus] = useState(false);
  const [dialog, setDialog] = useState<"pause" | "done" | null>(null);
  const [interviewReq, setInterviewReq] = useState(0);
  const [chatPrefill, setChatPrefill] = useState<string | undefined>();
  const [fillOpen, setFillOpen] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const [d, t, goals, anchors] = await Promise.all([
        api<Dashboard>("/dashboard"), api<Task[]>("/tasks"), api<{ id: number; slug: string }[]>("/goals"),
        api<{ id: number; goal_id: number | null }[]>("/anchors")]);
      const slug = Object.fromEntries(goals.map((g) => [g.id, g.slug]));
      setDash(d); setTasks(Object.fromEntries(t.map((x) => [x.id, x])));
      setAnchorGoal(Object.fromEntries(anchors.filter((a) => a.goal_id).map((a) => [a.id, slug[a.goal_id!]])));
      setVersion((v) => v + 1); setError(null);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) { clearKey(); setAuthed(false); return; }
      setError((e as Error).message);
    }
  }, []);

  // 30 s refresh only while the tab is visible: no background load when you're elsewhere.
  useEffect(() => {
    if (!authed) return;
    refresh();
    const tick = () => { if (document.visibilityState === "visible") refresh(); };
    const id = setInterval(tick, 30_000);
    document.addEventListener("visibilitychange", tick);
    return () => { clearInterval(id); document.removeEventListener("visibilitychange", tick); };
  }, [authed, refresh]);

  // Clicking a task opens its page (details, notes, chat); the form is for new tasks and schedule edits.
  const editTask = useCallback((id: number | null) => setForm({ open: true, taskId: id }), []);
  const openTask = useCallback((id: number | null) => (id === null ? editTask(null) : openTaskPage(id)), [editTask]);
  const current = dash?.current ?? null;
  const focusTask = dash?.focus && "id" in dash.focus ? (dash.focus as TaskDetail) : null;

  const actions = useMemo<PaletteAction[]>(() => [
    ...VIEWS.map((v) => ({ id: `go-${v}`, group: "Go to", label: { today: "Dashboard", chat: "Chat", tasks: "Tasks", calendar: "Calendar", plans: "Plans & backlog", goals: "Goals & finance", analytics: "Analytics", memory: "What Tempus knows", task: "Task", goal: "Goal" }[v], run: () => go(v) })),
    { id: "add", group: "Do", label: "Add a task", hint: "verified before it's saved", run: () => openTask(null) },
    { id: "chat", group: "Do", label: "Plan with chat", run: () => go("chat") },
    ...(dash?.next[0] && dash.next[0].status === "planned" && !current ? [{ id: "start", group: "Do", label: `Start: ${dash.next[0].title}`, run: () => api(`/blocks/${dash.next[0].id}/start`, { method: "POST" }).then(refresh) }] : []),
    ...(current ? [{ id: "focus", group: "Do", label: `Focus mode: ${current.title}`, run: () => setFocus(true) }] : []),
    ...(current?.status === "active" && current.task_id ? [{ id: "pause", group: "Do", label: "Pause current task", run: () => setDialog("pause") }] : []),
    ...(current ? [{ id: "done", group: "Do", label: "Complete current block", run: () => setDialog("done") }] : []),
    { id: "review", group: "Do", label: "End-of-day review", run: () => setReview(true) },
    { id: "fill", group: "Do", label: "Fill my free time (profile-based day strategy)", run: () => setFillOpen(true) },
    { id: "profile", group: "Settings", label: "Edit my profile (what I do, want, why, how I work)", run: () => { go("chat"); setInterviewReq((n) => n + 1); } },
    { id: "today", group: "Go to", label: "Jump to today", run: () => go("today", isoDay(new Date())) },
    { id: "theme", group: "Settings", label: "Toggle theme (light / dark / system)", run: () => { cycleTheme(); } },
  ], [dash, current, openTask, refresh]);

  if (!authed) return <KeyGate onDone={() => setAuthed(true)} />;
  if (!dash) return <div className="p-8 text-sm text-muted">{error ? <ErrorText error={error} /> : "Loading…"}</div>;

  return (
    <div className="flex min-h-screen">
      <Sidebar view={view} onReview={() => setReview(true)} onPalette={() => window.dispatchEvent(new KeyboardEvent("keydown", { key: "k", ctrlKey: true }))} />
      <main className="min-w-0 flex-1">
        <div className="sticky top-0 z-20 flex items-center gap-3 border-b border-line bg-wash/90 px-5 py-2 backdrop-blur">
          <div className="mr-auto flex items-center gap-2 text-xs text-muted">
            <div className="h-1.5 w-32 overflow-hidden rounded bg-line"><div className="h-full rounded bg-accent" style={{ width: pct(dash.today.progress) }} /></div>
            today {pct(dash.today.progress)} · {dash.goals.filter((g) => g.kind === "habit").map((g) => `${g.title} ${pct(g.odds.p_hit_target)}`).join(" · ")}
          </div>
          <Button onClick={() => openTask(null)}><Plus size={14} /> Task</Button>
          <AiBell version={version} />
          <Button variant="primary" onClick={() => go("chat")}><MessageSquare size={14} /> Chat</Button>
        </div>
        <div className="mx-auto max-w-7xl p-5">
          <ErrorText error={error} />
          {view === "chat" && <ChatDrawer open asPage onClose={() => go("today")} onChanged={refresh}
            onGhost={(g) => { setGhost(g); if (g) go("today"); }} interviewRequest={interviewReq} prefill={chatPrefill} />}
          {view === "tasks" && <TasksView version={version} onChanged={refresh} />}
          {view === "goal" && goalSlug && <GoalPage slug={goalSlug} onChanged={refresh} onBack={() => history.back()} />}
          {view === "task" && taskId !== null && <TaskPage taskId={taskId} onEdit={editTask} onChanged={refresh} onBack={() => history.back()} />}
          {view === "today" && <TodayView day={day} dash={dash} tasks={tasks} anchorGoal={anchorGoal} ghost={ghost} version={version}
            onChanged={refresh} onEdit={openTask} onFocus={() => setFocus(true)} clearGhost={() => setGhost(null)} onFill={() => setFillOpen(true)} onReview={() => setReview(true)}
            onChat={(t) => { setChatPrefill(t); go("chat"); }} />}
          {view === "calendar" && <CalendarView day={day} tasks={tasks} version={version} onChanged={refresh} onEdit={openTask} />}
          {view === "plans" && <PlansView tasks={tasks} version={version} onChanged={refresh} onEdit={openTask} onChat={() => go("chat")} />}
          <Suspense fallback={<p className="text-sm text-muted">Loading view…</p>}>
            {view === "goals" && <GoalsFinanceView goals={dash.goals} version={version} onChanged={refresh} />}
            {view === "analytics" && <AnalyticsView version={version} />}
            {view === "memory" && <MemoryView version={version} onProfile={() => { go("chat"); setInterviewReq((n) => n + 1); }} />}
          </Suspense>
        </div>
      </main>

      <TaskForm open={form.open} taskId={form.taskId} goals={dash.goals} blocks={[]} tiers={Object.fromEntries(Object.values(tasks).map((t) => [t.id, t.tier]))}
        onClose={() => setForm({ open: false, taskId: null })} onLocked={refresh} onGhost={setGhost} />
      <CommandPalette actions={actions} tasks={Object.values(tasks)} onOpenTask={openTask} />
      <ReviewDialog open={review} onClose={() => setReview(false)} onDone={refresh} />
      <DayFillDialog open={fillOpen} onClose={() => setFillOpen(false)} onDone={refresh} />
      <DriftNudge onChanged={refresh} />
      <FreeTimePrompt onChanged={refresh} onChat={(t) => { setChatPrefill(t); go("chat"); }} />
      {focus && current && (
        <FocusMode block={current} task={focusTask} onExit={() => setFocus(false)} onPause={() => setDialog("pause")} onComplete={() => setDialog("done")} />
      )}
      {current && <PauseDialog open={dialog === "pause"} block={current} onClose={() => setDialog(null)} onDone={() => { setFocus(false); refresh(); }} />}
      {current && <CompleteDialog open={dialog === "done"} block={current} onClose={() => setDialog(null)} onDone={() => { setFocus(false); refresh(); }} />}
    </div>
  );
}

function KeyGate({ onDone }: { onDone: () => void }) {
  const [key, setK] = useState("");
  const [error, setError] = useState<string | null>(null);
  return (
    <div className="mx-auto mt-24 max-w-sm">
      <Card className="space-y-3">
        <h1 className="text-lg">Tempus</h1>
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
