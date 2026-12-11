package app.tempus.data

import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonElement

// Rows of the Supabase mirror the PC pushes (see supabase/migrations). Unknown fields are ignored
// so the PC can add columns without breaking older phone builds.
val json = Json { ignoreUnknownKeys = true; explicitNulls = false; encodeDefaults = true }

@Serializable data class ChecklistItem(val id: String = "", val title: String = "", val done: Boolean = false, val notes: String = "")

@Serializable data class RTask(
    val id: Long, val title: String, val tier: Int = 2, val status: String = "pending", val importance: Int = 3,
    val estimate_min: Int = 0, val remaining_min: Int = 0, val cognitive_demand: String = "free_time",
    val deadline: String? = null, val goal_slug: String? = null, val why: String = "", val notes: String = "",
    val checklist: List<ChecklistItem> = emptyList(), val time_windows_text: String = "any",
    val practice: Boolean = false, val context: Map<String, String> = emptyMap(), val area: String = "other",
    val fixed: Boolean = false, val remind_min: Int? = null, val alarm: Boolean = false, val not_before: String? = null,
    val ai: AiSuggest? = null,
)
// The playbook (sync_state "playbook"): techniques tried one small experiment a day
@Serializable data class PlayCardM(
    val key: String, val name: String, val area: String = "", val source: String = "library", val status: String = "active",
    val what: String = "", val why: String = "", val evidence: String = "", val source_url: String? = null,
    val wins: Int = 0, val losses: Int = 0, val rate: Double? = null, val level: Int = 1, val levels: List<String> = emptyList(),
    val references: List<Reference> = emptyList(), val estimate: Double = 0.5, val fit: List<String> = emptyList(),
)
/** A study you can open (authors, year, title, venue, DOI link) and what it found. */
@Serializable data class Reference(val authors: String = "", val year: Int? = null, val title: String = "", val venue: String = "",
    val url: String = "", val finding: String = "")
@Serializable data class Field(val key: String = "", val name: String = "")
@Serializable data class TodayExp(val kind: String = "", val label: String = "", val task_id: Long? = null, val answer: String? = null,
    val why: List<String> = emptyList())
@Serializable data class RecentExp(val day: String = "", val kind: String = "", val label: String = "", val outcome: String? = null)
@Serializable data class PlaybookState(val today: TodayExp? = null, val cards: List<PlayCardM> = emptyList(), val recent: List<RecentExp> = emptyList(),
    val method: Reference? = null, val fields: List<Field> = emptyList())

/** Tempus's suggestions for a task, kept apart from your notes (rewritten when your notes change). */
@Serializable data class AiSuggest(val approach: String = "", val tips: List<String> = emptyList(), val steps: List<String> = emptyList(),
    val research: List<ResearchTip> = emptyList())
@Serializable data class ResearchTip(val tip: String = "", val title: String = "", val url: String = "")

@Serializable data class RBlock(
    val id: Long, val task_id: Long? = null, val title: String, val kind: String, val start_at: String,
    val end_at: String, val status: String, val tier: Int? = null, val why: String = "", val goal_slug: String? = null,
    val area: String = "other",
)

@Serializable data class RGoal(
    val slug: String, val title: String, val why: String = "", val kind: String = "habit",
    val p_hit_target: Double? = null, val ci_lo: Double? = null, val ci_hi: Double? = null, val n: Int = 0,
    val area: String = "other", val status: String = "active", val slot: GoalSlot? = null,
)
@Serializable data class GoalSlot(val start: String = "", val minutes: Int = 30, val days: List<String> = emptyList(), val days_text: String = "")
@Serializable data class RGoalComment(val id: String, val goal_slug: String, val body: String, val source: String,
    val change_set: ChangeSet? = null, val created_at: String = "")

@Serializable data class Question(val key: String, val question: String, val choices: List<String>? = null, val default: String? = null)
@Serializable data class OptionPreview(val title: String, val start_at: String, val end_at: String)
@Serializable data class PlanOption(
    val key: String, val label: String, val tradeoff: String = "", val recommended: Boolean = false,
    val preview: List<OptionPreview>? = null,
)
@Serializable data class RStrategy(
    val id: Long, val title: String, val status: String,
    val questions: List<Question>? = null, val options: List<PlanOption>? = null,
)

@Serializable data class TaskOption(val key: String, val label: String, val detail: String = "", val kind: String = "", val chosen: Boolean = false)
@Serializable data class ChangeRow(val id: String, val field: String = "", val label: String)
@Serializable data class BlockSpan(val start_at: String, val end_at: String)
@Serializable data class ChangeSet(
    val status: String = "proposed", val rows: List<ChangeRow> = emptyList(), val consequence: String = "",
    val before: List<BlockSpan> = emptyList(), val after: List<BlockSpan> = emptyList(),
)
@Serializable data class RComment(
    val id: String, val task_id: Long, val body: String, val source: String, val intent: String? = null, val created_at: String,
    val options: List<TaskOption>? = null, val change_set: ChangeSet? = null,
)
@Serializable data class RNudge(
    val id: Long, val kind: String, val task_id: Long? = null, val block_id: Long? = null, val message: String, val evidence: String = "",
    val suggestions: List<Suggestion> = emptyList(), val gap_start: String? = null, val gap_end: String? = null,
)
/** One-tap answers to "Not ready" and "why didn't it happen?" (the PC: services/whys.py). */
val WHY_REASONS = listOf("tired" to "Too tired", "busy" to "Something came up", "not_now" to "Not important now",
    "blocked" to "I'm stuck", "forgot" to "I forgot")

@Serializable data class RExperiment(val id: Long, val task_id: Long? = null, val label: String)

/** Planning chat (mirrored from the PC). card.kind == "proposal" means: confirm to set it up. */
// The assistant's cards (same contract as the PC chat; see web/AGENTS.md "Message cards").
@Serializable data class ChangeLine(val text: String = "", val ok: Boolean = true, val op: String = "", val task_id: Long? = null)
@Serializable data class PendingAction(val id: String = "", val op: String = "", val label: String = "", val task_id: Long? = null)
@Serializable data class Candidate(val kind: String = "", val id: Long = 0, val title: String = "", val detail: String = "")
@Serializable data class Stage(val stage: String = "", val detail: String = "", val ms: Int = 0)
@Serializable data class SkillTrace(val skill: String = "", val read: Boolean = false, val wrote: List<String> = emptyList())
@Serializable data class ChatCard(
    val kind: String = "", val answered: Boolean = false, val proposal: kotlinx.serialization.json.JsonObject? = null,
    val status: String = "", val lines: List<ChangeLine> = emptyList(), val actions: List<PendingAction> = emptyList(),
    val candidates: List<Candidate> = emptyList(), val pipeline: List<Stage> = emptyList(), val trace: List<SkillTrace> = emptyList(),
)
@Serializable data class RChat(
    val id: String, val role: String, val content: String, val card: ChatCard? = null, val created_at: String = "",
    val session_id: Long? = null, val client_key: String? = null,
    val local_state: String? = null, // only on the phone: "sending" | "waiting" | "error: …" (never from the PC)
)
/** One conversation (mirrored from the PC; a chat you just started on the phone has a negative id until the PC opens it). */
@Serializable data class RChatSession(
    val id: Long, val client_key: String? = null, val title: String = "New chat", val focus_kind: String = "general",
    val focus_id: Long? = null, val focus_label: String = "Chat", val focus_slug: String? = null, val pending: Int = 0, val status: String = "open", val updated_at: String = "",
) {
    fun owns(m: RChat) = (id > 0 && m.session_id == id) || (client_key != null && m.client_key == client_key)
}

@Serializable data class Suggestion(
    val title: String, val minutes: Int, val why: String = "", val source: String = "",
    val task_id: Long? = null, val goal_slug: String? = null,
)
@Serializable data class RFreeTime(val id: String, val start_at: String, val end_at: String, val minutes: Int, val suggestions: List<Suggestion> = emptyList())

@Serializable data class RReward(
    val id: String, val kind: String, val minutes: Int, val reason: String = "", val task_id: Long? = null,
    val block_id: Long? = null, val source: String = "pc", val created_at: String = "",
)

@Serializable data class RActivity(val id: String, val kind: String, val summary: String, val task_id: Long? = null, val created_at: String = "")

@Serializable data class DayStyle(val break_min: Int = 10, val max_block_min: Int = 90, val focus_cap_min: Int = 300)
@Serializable data class DayInfo(
    val date: String = "", val focus_min: Int = 0, val blocks: Int = 0, val summary: String = "", val overloaded: Boolean = false,
    val since_review: List<String> = emptyList(), val reviewed_today: Boolean = false, val review_due: Boolean = false,
    val style: DayStyle = DayStyle(), val recap: DayRecap? = null, val experiment: RExperiment? = null,
    val repeat_offer: List<RepeatItem> = emptyList(),
)
@Serializable data class RepeatItem(val title: String, val minutes: Int = 30, val area: String = "other", val start_at: String, val label: String = "")
@Serializable data class DayRecap(val done_min: Int = 0, val blocks_done: Int = 0, val blocks_planned: Int = 0, val earned_min: Int = 0)

@Serializable data class StatNums(
    val focus_today_min: Int = 0, val focus_yesterday_min: Int = 0, val blocks_done: Int = 0, val blocks_planned: Int = 0,
    val streak_days: Int = 0, val earned_today_min: Int = 0, val week_focus_min: Int = 0, val last_week_focus_min: Int = 0,
)
@Serializable data class InsightPoint(val kind: String = "", val text: String)
@Serializable data class DayFocus(val date: String, val planned_min: Int = 0, val done_min: Int = 0)
@Serializable data class StatsInfo(
    val stats: StatNums = StatNums(), val headline: String = "", val points: List<InsightPoint> = emptyList(),
    val days: List<DayFocus> = emptyList(), val areas: Map<String, Int> = emptyMap(),
)

/** listening: how the PC hears the phone right now: "realtime" | "watching" (checks every 15 s) | "off". */
/** Chosen on the PC (accent colour, where the sky dome is seen from); the phone follows (sync_state "appearance"). */
@Serializable data class Appearance(val accent: String = "#ededed", val on_accent: String = "#0a0a0a", val sky: SkyPoint? = null)
@Serializable data class SkyPoint(val lat: Double, val lon: Double)

@Serializable data class PcState(val state: String = "offline", val last_push: String? = null, val tz: String? = null, val listening: String = "",
    val schema_behind: List<String> = emptyList())

// Money (mirrored from the PC; the owner allowed finance on the relay)
@Serializable data class RMoney(
    val id: String, val occurred_on: String, val amount: Double, val direction: String = "expense", val category: String = "other",
    val necessity: String = "useful", val note: String = "", val goal_slug: String? = null, val local: Boolean = false,
)
@Serializable data class MonthMoney(
    val month: String = "", val income: Double = 0.0, val spend: Double = 0.0, val net: Double = 0.0,
    val by_category: Map<String, Double> = emptyMap(), val by_necessity: Map<String, Double> = emptyMap(),
)
@Serializable data class MoneyInsight(val kind: String = "", val text: String = "", val category: String? = null, val goal: String? = null,
    val reference: Reference? = null)
@Serializable data class SavingsGoal(val slug: String, val title: String, val target: Double = 0.0, val saved: Double = 0.0, val target_date: String? = null)
@Serializable data class MoneyState(
    val month: MonthMoney = MonthMoney(), val insights: List<MoneyInsight> = emptyList(), val goals: List<SavingsGoal> = emptyList(),
    val categories: List<String> = emptyList(), val currency: String = "",
)
@Serializable data class RSyncState(val key: String, val value: JsonElement)

@Serializable data class RemoteOutbox(val id: String, val status: String, val result: JsonElement? = null)
