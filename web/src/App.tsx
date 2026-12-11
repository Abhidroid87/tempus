import { Suspense, lazy, useCallback, useEffect, useMemo, useState } from "react";
import type { Block, Dashboard, Ghost, ProfileDoc, Task, TaskDetail } from "./api";
import { ApiError, api, captureKeyFromUrl, clearKey, getKey, setKey } from "./api";
import { ChatView } from "./views/ChatView";
import { PlaybookView } from "./views/PlaybookView";
import { subscribeLive } from "./lib/live";
import { CommandPalette, type PaletteAction } from "./components/CommandPalette";
import { DayFillDialog } from "./components/DayFill";
import { CompleteDialog, PauseDialog } from "./components/FocusCard";
import { FocusDock } from "./components/FocusDock";
import { FocusMode } from "./components/FocusMode";
import { ReviewDialog } from "./components/ReviewDialog";
import { Sidebar } from "./components/Sidebar";
import { TopNav } from "./components/TopNav";
import { TaskForm } from "./components/TaskForm";
import { Button, Card, ErrorText, Input } from "./components/ui";
import { VIEWS, go, isoDay, openTaskPage, useRoute } from "./lib/router";
import { TaskPage } from "./views/TaskPage";
import { TasksView } from "./views/TasksView";
import { DashboardView } from "./views/DashboardView";
import { TrackerView } from "./views/TrackerView";
import { GoalPage } from "./views/GoalPage";
import { applyTheme, loadAppearance } from "./lib/theme";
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
  const [mobileNav, setMobileNav] = useState(false);
  const [dialog, setDialog] = useState<{ kind: "pause" | "done"; block: Block } | null>(null);
  const [interviewReq, setInterviewReq] = useState(false);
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

  // Live: refresh whenever anything changes (this browser, the phone or the AI); a slow safety-net poll
  // only while the tab is visible, and a refresh when you come back to it.
  useEffect(() => {
    if (!authed) return;
    void loadAppearance();
    refresh();
    const stop = subscribeLive(() => { if (document.visibilityState === "visible") void refresh(); });
    const tick = () => { if (document.visibilityState === "visible") refresh(); };
    const id = setInterval(tick, 5 * 60_000);
    document.addEventListener("visibilitychange", tick);
    return () => { stop(); clearInterval(id); document.removeEventListener("visibilitychange", tick); };
  }, [authed, refresh]);

  // The profile interview is asked once, on the Profile page, never in chat.
  useEffect(() => {
    if (!authed) return;
    api<ProfileDoc>("/profile/doc").then((p) => {
      let asked = false;
      try { asked = !!localStorage.getItem("tempus.profileAsked"); localStorage.setItem("tempus.profileAsked", "1"); } catch { /* ignore */ }
      if (!p.interview_done && !asked) { setInterviewReq(true); go("memory"); }
    }).catch(() => undefined);
  }, [authed]);

  // Clicking a task opens its page (details, notes, chat); the form is for new tasks and schedule edits.
  const editTask = useCallback((id: number | null) => setForm({ open: true, taskId: id }), []);
  const openTask = useCallback((id: number | null) => (id === null ? editTask(null) : openTaskPage(id)), [editTask]);
  const current = dash?.current ?? null;
  const focusTask = dash?.focus && "id" in dash.focus ? (dash.focus as TaskDetail) : null;

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || (e.target as HTMLElement | null)?.isContentEditable) return;
      if (e.key.toLowerCase() === "f" && !e.ctrlKey && !e.metaKey && !e.altKey && current) {
        e.preventDefault();
        setFocus((v) => !v);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => { window.removeEventListener("keydown", onKey); };
  }, [current]);

  const actions = useMemo<PaletteAction[]>(() => [
    ...VIEWS.map((v) => ({ id: `go-${v}`, group: "Go to", label: { today: "Dashboard", tracker: "Time tracker", chat: "Chat", tasks: "Tasks", calendar: "Calendar", plans: "Plans & backlog", goals: "Goals & finance", analytics: "Analytics", memory: "Profile & what Tempus knows", playbook: "Playbook", task: "Task", goal: "Goal" }[v], run: () => go(v) })),
    { id: "add", group: "Do", label: "Add a task", hint: "verified before it's saved", run: () => openTask(null) },
    { id: "chat", group: "Do", label: "Plan with chat", run: () => go("chat") },
    ...(dash?.next[0] && dash.next[0].status === "planned" && !current ? [{ id: "start", group: "Do", label: `Start: ${dash.next[0].title}`, run: () => api(`/blocks/${dash.next[0].id}/start`, { method: "POST" }).then(refresh) }] : []),
    ...(current ? [{ id: "focus", group: "Do", label: `Focus mode: ${current.title}`, hint: "F", run: () => setFocus(true) }] : []),
    ...(current?.status === "active" && current.task_id ? [{ id: "pause", group: "Do", label: "Pause current task", run: () => setDialog({ kind: "pause", block: current }) }] : []),
    ...(current ? [{ id: "done", group: "Do", label: "Complete current block", run: () => setDialog({ kind: "done", block: current }) }] : []),
    { id: "review", group: "Do", label: "End-of-day review", run: () => setReview(true) },
    { id: "fill", group: "Do", label: "Fill my free time (profile-based day strategy)", run: () => setFillOpen(true) },
    { id: "profile", group: "Settings", label: "My profile (About me, the interview)", run: () => go("memory") },
    { id: "today", group: "Go to", label: "Jump to today", run: () => go("today", isoDay(new Date())) },
    { id: "accent", group: "Settings", label: "Accent colour & sky location", run: () => { window.dispatchEvent(new Event("tempus:appearance-open")); } },
  ], [dash, current, openTask, refresh]);

  if (!authed) return <KeyGate onDone={() => setAuthed(true)} />;
  if (!dash) return <div className="p-8 text-sm text-muted">{error ? <ErrorText error={error} /> : "Loading…"}</div>;

  const isDashboard = view === "today" && day === isoDay(new Date());

  return (
    <div className="flex min-h-screen bg-wash text-ink">
      <Sidebar
        view={view}
        current={current}
        mobileOpen={mobileNav}
        onCloseMobile={() => setMobileNav(false)}
        onFocus={() => setFocus(true)}
      />
      <main className="min-w-0 flex-1">
        <TopNav view={view} version={version} onReview={() => setReview(true)} onAdd={() => openTask(null)}
          onChanged={refresh} onChat={(t) => { setChatPrefill(t); go("chat"); }}
          onMenu={() => setMobileNav(true)}
          onPalette={() => window.dispatchEvent(new KeyboardEvent("keydown", { key: "k", ctrlKey: true }))} />
        <div className="mx-auto max-w-[1440px] p-4 sm:p-6">
          <ErrorText error={error} />
          {view === "chat" && <ChatView onChanged={refresh} prefill={chatPrefill} />}
          {view === "tasks" && <TasksView version={version} onChanged={refresh} />}
          {view === "goal" && goalSlug && <GoalPage slug={goalSlug} onChanged={refresh} onBack={() => history.back()} />}
          {view === "task" && taskId !== null && <TaskPage taskId={taskId} onEdit={editTask} onChanged={refresh} onBack={() => history.back()} />}
          {isDashboard && <DashboardView dash={dash} tasks={tasks} version={version} onChanged={refresh}
            onReview={() => setReview(true)} onChat={(t) => { setChatPrefill(t); go("chat"); }}
            onFill={() => setFillOpen(true)} onFocus={() => setFocus(true)}
            onPauseBlock={(block) => setDialog({ kind: "pause", block })}
            onCompleteBlock={(block) => setDialog({ kind: "done", block })}
            onPalette={() => window.dispatchEvent(new KeyboardEvent("keydown", { key: "k", ctrlKey: true }))} />}
          {view === "tracker" && <TrackerView tasks={tasks} version={version} />}
          {view === "today" && !isDashboard && <TodayView day={day} dash={dash} tasks={tasks} anchorGoal={anchorGoal} ghost={ghost} version={version}
            onChanged={refresh} onEdit={openTask} onFocus={() => setFocus(true)} clearGhost={() => setGhost(null)} onFill={() => setFillOpen(true)} onReview={() => setReview(true)}
            onChat={(t) => { setChatPrefill(t); go("chat"); }} />}
          {view === "calendar" && <CalendarView day={day} tasks={tasks} version={version} onChanged={refresh} onEdit={openTask} />}
          {view === "plans" && <PlansView tasks={tasks} version={version} onChanged={refresh} onEdit={openTask} onChat={() => go("chat")} />}
          <Suspense fallback={<p className="text-sm text-muted">Loading view…</p>}>
            {view === "goals" && <GoalsFinanceView goals={dash.goals} version={version} onChanged={refresh} />}
            {view === "analytics" && <AnalyticsView version={version} />}
            {view === "playbook" && <PlaybookView version={version} onChanged={refresh} />}
            {view === "memory" && <MemoryView version={version} startInterview={interviewReq} onInterviewDone={() => setInterviewReq(false)} />}
          </Suspense>
        </div>
      </main>

      {current && !isDashboard && !focus && (
        <FocusDock
          block={current}
          task={current.task_id ? tasks[current.task_id] : undefined}
          onChanged={refresh}
          onFocus={() => setFocus(true)}
          onPause={() => setDialog({ kind: "pause", block: current })}
          onDone={() => setDialog({ kind: "done", block: current })}
        />
      )}

      <TaskForm open={form.open} taskId={form.taskId} goals={dash.goals} blocks={[]} tiers={Object.fromEntries(Object.values(tasks).map((t) => [t.id, t.tier]))}
        onClose={() => setForm({ open: false, taskId: null })} onLocked={refresh} onGhost={setGhost} />
      <CommandPalette actions={actions} tasks={Object.values(tasks)} onOpenTask={openTask} />
      <ReviewDialog open={review} onClose={() => setReview(false)} onDone={refresh} />
      <DayFillDialog open={fillOpen} onClose={() => setFillOpen(false)} onDone={refresh} />
      {focus && current && (
        <FocusMode block={current} task={focusTask} onExit={() => setFocus(false)}
          onPause={() => setDialog({ kind: "pause", block: current })}
          onComplete={() => setDialog({ kind: "done", block: current })} />
      )}
      {dialog && <PauseDialog open={dialog.kind === "pause"} block={dialog.block} onClose={() => setDialog(null)} onDone={() => { setFocus(false); refresh(); }} />}
      {dialog && <CompleteDialog open={dialog.kind === "done"} block={dialog.block} onClose={() => setDialog(null)} onDone={() => { setFocus(false); refresh(); }} />}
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
