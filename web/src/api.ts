// Tiny API client. The key arrives once via `tempus ui` as #key=... (a URL fragment is never sent
// to any server), then lives in localStorage for this browser only.
const KEY = "tempus.apiKey";

export function captureKeyFromUrl(): void {
  const m = location.hash.match(/key=([^&]+)/);
  if (m) {
    localStorage.setItem(KEY, decodeURIComponent(m[1]));
    history.replaceState(null, "", location.pathname);
  }
}
export const getKey = () => localStorage.getItem(KEY) ?? "";
export const setKey = (k: string) => localStorage.setItem(KEY, k.trim());
export const clearKey = () => localStorage.removeItem(KEY);

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export async function api<T = unknown>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const { json, ...rest } = init;
  const res = await fetch(`/v1${path}`, {
    ...rest,
    method: rest.method ?? (json !== undefined ? "POST" : "GET"),
    headers: { "X-Tempus-Key": getKey(), ...(json !== undefined ? { "Content-Type": "application/json" } : {}) },
    body: json !== undefined ? JSON.stringify(json) : rest.body,
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      // FastAPI validation errors arrive as a list; turn them into one readable sentence.
      detail = typeof body.detail === "string" ? body.detail
        : Array.isArray(body.detail)
          ? body.detail.map((d: { loc?: unknown[]; msg: string }) =>
              `${String(d.loc?.[d.loc.length - 1] ?? "input").replace(/_/g, " ")}: ${d.msg.replace(/^Value error, /, "")}`).join(" · ")
          : JSON.stringify(body.detail);
    } catch { /* not JSON */ }
    throw new ApiError(res.status, detail);
  }
  return res.json() as Promise<T>;
}

// ---------------------------------------------------------------- types (mirror tempus/schemas.py)
export type Tier = 1 | 2 | 3;
export interface Block {
  id: number; task_id: number | null; anchor_id: number | null; start_at: string; end_at: string;
  status: string; why: string; title: string; kind?: "task" | "goal" | "routine"; area?: string; goal_slug?: string | null;
}
export interface ChecklistItem { id: string; title: string; done: boolean; notes?: string }
export interface TaskOption { key: string; label: string; detail: string; kind: string; minutes: number; until: string; chosen?: boolean }
export interface ChangeRow { id: string; field: string; label: string; key?: string; from?: unknown; to: unknown }
export interface ChangeSet {
  status: "proposed" | "applied" | "discarded" | "revised"; rows: ChangeRow[]; consequence?: string; applied?: string[];
  before?: { start_at: string; end_at: string }[]; after?: { start_at: string; end_at: string }[];
}
export interface Comment {
  id: number; body: string; source: string; intent: string | null; created_at: string; options?: TaskOption[] | null;
  change_set?: ChangeSet | null;
}
export interface Task {
  id: number; title: string; tier: Tier; importance: number; status: string; estimate_min: number;
  remaining_min: number; cognitive_demand: "fresh_mind" | "free_time"; deadline: string | null;
  not_before: string | null; goal_id: number | null; strategy_id: number | null; why: string; notes: string;
  source: string; checklist: ChecklistItem[]; time_windows: unknown[] | null; time_windows_text: string;
  area?: string; fixed?: boolean; remind_min?: number | null; alarm?: boolean;
}
export interface TaskDetail extends Task {
  goal: { slug: string; title: string; why: string } | null;
  strategy: { id: number; title: string } | null;
  comments: Comment[]; upcoming: Block[]; evidence: string[]; vault_note: string; context: Record<string, string>;
  ai?: { approach?: string; tips?: string[]; steps?: string[]; research?: { tip: string; title: string; url: string }[] } | null;  // Tempus's suggestions, apart from your notes
}
export interface AiActivity { id: number; kind: string; summary: string; task_id: number | null; seen: boolean; created_at: string }
export interface TaskChatReply { intent: string; reply: string; change_set: ChangeSet | null; comment_id: number; task: TaskDetail }
export interface Odds { done: number; missed: number; n: number; mean: number; ci90: [number, number]; p_hit_target: number; window_days: number }
export interface GoalSummary { slug: string; title: string; kind: string; why: string; area?: string; odds: Odds }
export interface Strategy { id: number; title: string; status: string; questions: Question[] | null; options: Option[] | null; chosen_option: string | null }
export interface Dashboard {
  now: string;
  today: { planned_min: number; done_min: number; progress: number };
  current: Block | null;
  focus: (TaskDetail & { anchor?: undefined }) | { anchor: { id: number; title: string; why: string; kind: string }; goal: TaskDetail["goal"] } | null;
  next: Block[]; goals: GoalSummary[]; pending_strategies: Strategy[]; model: string; vault_name: string;
}
export interface Check { level: "block" | "warn" | "info" | "ok"; code: string; message: string }
export interface Ghost { task_id: number | null; anchor_id: number | null; draft: boolean; title: string; start_at: string; end_at: string }
export interface Verification {
  lockable: boolean; checks: Check[]; starts_at: string | null; ghost: Ghost[];
  impact: { status: string; conflict: boolean; moved: { title: string; shift_min: number }[]; bumped: { title: string; unscheduled_min: number }[] };
  alignment: { checked: boolean; goal?: string; fit?: string; reason?: string };
}
export interface Question { key: string; question: string; choices?: string[]; default?: string; type?: string }
export interface PatternCheck {
  task_id: number; pattern: boolean; insights: string[]; advice: string | null;
  alternatives: { key: "split" | "peak" | "lighter"; label: string; detail: string }[];
}
export interface TaskDraft {
  title: string; estimate_min: number; tier: 1 | 2 | 3; deadline: string | null; cognitive_demand: "fresh_mind" | "free_time";
  time_windows: string | null; goal_slug: string | null; why: string;
}
export interface Profile {
  questions: { key: string; question: string }[]; answers: Record<string, string>; complete: boolean;
  summary: { identity?: string; aspirations?: { title: string; why: string }[]; work_style?: string; preferred_block_min?: number;
    peak_hours?: string; low_hours?: string; availability_text?: string; pitfalls?: string[]; pending?: boolean };
}
export interface Option {
  key: string; label: string; mode: string; recommended: boolean; tradeoff: string;
  preview?: { title: string; start_at: string; end_at: string }[];
  tasks: { title: string; estimate_min: number; cognitive_demand: string }[];
}
export interface WaitingFor {
  kind: "questions" | "options"; strategy_id: number;
  draft?: { summary: string; tasks: { title: string; estimate_min: number; cognitive_demand: string }[] };
  questions?: Question[]; options?: Option[];
}
export interface Proposal {
  kind: "goal" | "goal_item" | "task" | "plan"; title: string; why?: string; schedule_text?: string; goal_title?: string;
  minutes?: number; deadline?: string | null; time_windows?: string; area?: string;
  steps?: string[]; estimate_hint?: string | null;
  start_at?: string | null; fixed?: boolean; priority?: "normal" | "high" | "critical"; remind_min?: number | null; alarm?: boolean;
}
export interface PracticeItem { id: number; title: string; deadline: string | null; notes: string }
export interface GoalDetail {
  slug: string; title: string; why: string; area: string; kind: string; status: string;
  slot: { start: string; minutes: number; days: string[]; days_text: string; flex_min: number; active: boolean } | null;
  odds: Odds; upcoming: { id: number; start_at: string; end_at: string; status: string }[]; lessons: PracticeItem[];
  comments: { id: number; body: string; source: string; change_set: ChangeSet | null; created_at: string }[];
}
export interface ChatMsg {
  id: number; role: "user" | "assistant"; content: string; created_at: string;
  card: null | { kind: "strategy"; strategy_id: number; waiting_for: WaitingFor | null }
       | { kind: "task_verification"; draft: Record<string, unknown>; verification: Verification }
       | { kind: "task_questions"; draft: TaskDraft; goals: string[] }
       | { kind: "proposal"; proposal: Proposal; preview?: import("./components/MiniTimeline").Preview | null }
       | { kind: "thread_end" }
       | { kind: "change_confirm"; action: "drop" | "defer"; until: string; reasons: string[];
           candidates: { kind: "task" | "plan"; id: number; title: string; detail: string; check?: PatternCheck }[] };
}
export interface ActivityDay { available: boolean; reason?: string; events: { start_at: string; end_at: string; app: string; title: string }[]; afk: { start_at: string; end_at: string }[] }
export interface Journal { goal: string; date: string; exists: boolean; did_today: string; next_ideas: string }

// ---------------------------------------------------------------- formatting
// 12-hour clock everywhere ("2:30 PM"); hourLabel for axis ticks ("6 AM", "12 PM").
export const clock12 = (d: Date) => d.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit", hour12: true });
export const hm = (iso: string) => clock12(new Date(iso));
export const hourLabel = (h: number) => {
  const hh = ((Math.floor(h) % 24) + 24) % 24;
  return `${hh % 12 === 0 ? 12 : hh % 12} ${hh < 12 ? "AM" : "PM"}`;
};
export const mins = (m: number) => (m >= 60 ? `${Math.floor(m / 60)}h${String(m % 60).padStart(2, "0")}` : `${m}m`);
export const pct = (x: number) => `${Math.round(x * 100)}%`;
export const today = () => new Date().toLocaleDateString("en-CA");

export interface DailyAnalytics {
  activitywatch: boolean;
  days: { date: string; planned_min: number; done_min: number; pc_active_min: number; distracted_min: number }[];
  top_apps: { app: string; minutes: number }[];
}

// Refetch helper: a number that changes whenever something mutates data, so views reload.
export type Reload = { version: number; bump: () => void };

// ---- assistant (contract: web/AGENTS.md "Backend contract")
export type FocusKind = "general" | "task" | "goal" | "plan" | "day" | "new_task";
export interface PipelineStage { stage: string; detail: string; ms: number }
export interface SkillTrace { skill: string; read: boolean; wrote: string[] }
export interface ChangeLine { text: string; ok: boolean; op: string; task_id?: number | null }
export interface PendingAction { id: string; op: string; label: string; task_id?: number }
export interface AssistantCard {
  kind: "changes" | "which" | "info";
  status?: "applied" | "pending" | "undone" | "superseded";
  lines?: ChangeLine[];
  actions?: PendingAction[];
  candidates?: { kind: "task" | "plan"; id: number; title: string; detail?: string }[];
  answered?: boolean;
  trace?: SkillTrace[];
  pipeline?: PipelineStage[];
}
export interface AssistantMsg { id: number; session_id: number; role: "user" | "assistant"; content: string; card: AssistantCard | null; created_at: string }
export interface ChatSessionInfo {
  id: number; title: string; focus_kind: FocusKind; focus_id: number | null; focus_label: string; focus_slug: string | null;
  status: "open" | "archived"; summary: string; pending: number; updated_at: string; messages?: AssistantMsg[];
}
export interface FocusOptions {
  tasks: { id: number; title: string; area: string; next_at: string | null; minutes: number }[];
  goals: { id: number; title: string; area: string }[];
  plans: { id: number; title: string; status: string }[];
}
export interface ProfileDoc { doc: string; sections: string[]; interview_done: boolean; updated_at?: string | null }

// ---- playbook (contract: web/AGENTS.md)
export interface PlayCard {
  key: string; name: string; area: string; source: "library" | "research"; status: "active" | "proposed" | "off" | "declined";
  what: string; why: string; evidence: string; source_url?: string | null; wins: number; losses: number; rate: number | null;
  level: number; levels: string[];
  references: Reference[]; estimate: number; fit: string[];  // the studies; Tempus's estimate it works for you; why (your data)
}
export interface Reference { authors: string; year: number | null; title: string; venue: string; url: string; finding: string }
export interface Playbook {
  today: { kind: string; label: string; task_id: number | null; answer: "ok" | "removed" | null; why: string[] } | null;
  method: Reference;
  fields: { key: string; name: string }[];  // what Tempus researches
  cards: PlayCard[]; recent: { day: string; kind: string; label: string; outcome: "worked" | "did_not" | "unclear" | null }[];
}
