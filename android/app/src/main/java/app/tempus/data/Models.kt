package app.tempus.data

import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonElement

// Rows of the Supabase mirror the PC pushes (see supabase/migrations). Unknown fields are ignored
// so the PC can add columns without breaking older phone builds.
val json = Json { ignoreUnknownKeys = true; explicitNulls = false; encodeDefaults = true }

@Serializable data class ChecklistItem(val id: String = "", val title: String = "", val done: Boolean = false)

@Serializable data class RTask(
    val id: Long, val title: String, val tier: Int = 2, val status: String = "pending", val importance: Int = 3,
    val estimate_min: Int = 0, val remaining_min: Int = 0, val cognitive_demand: String = "free_time",
    val deadline: String? = null, val goal_slug: String? = null, val why: String = "", val notes: String = "",
    val checklist: List<ChecklistItem> = emptyList(), val time_windows_text: String = "any",
    val practice: Boolean = false, val context: Map<String, String> = emptyMap(), val area: String = "other",
    val fixed: Boolean = false, val remind_min: Int? = null, val alarm: Boolean = false, val not_before: String? = null,
)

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
    val id: Long, val kind: String, val task_id: Long? = null, val message: String, val evidence: String = "",
    val suggestions: List<Suggestion> = emptyList(), val gap_start: String? = null, val gap_end: String? = null,
)
@Serializable data class RExperiment(val id: Long, val task_id: Long? = null, val label: String)

/** Planning chat (mirrored from the PC). card.kind == "proposal" means: confirm to set it up. */
@Serializable data class ProposalCard(val kind: String = "", val answered: Boolean = false, val proposal: kotlinx.serialization.json.JsonObject? = null)
@Serializable data class RChat(val id: String, val role: String, val content: String, val card: ProposalCard? = null, val created_at: String = "")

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

@Serializable data class PcState(val state: String = "offline", val last_push: String? = null, val tz: String? = null)
@Serializable data class RSyncState(val key: String, val value: JsonElement)

@Serializable data class RemoteOutbox(val id: String, val status: String, val result: JsonElement? = null)
