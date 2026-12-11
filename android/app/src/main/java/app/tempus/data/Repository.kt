package app.tempus.data

import android.content.Context
import android.os.Build
import app.tempus.rewards.RewardRules
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.decodeFromJsonElement
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.double
import kotlinx.serialization.json.int
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.long
import kotlinx.serialization.json.longOrNull
import kotlinx.serialization.json.put
import java.time.Instant
import java.time.LocalDate
import java.time.OffsetDateTime
import java.util.UUID

/** What the screens render: the PC's mirror with your not-yet-applied actions layered on top. */
data class Snapshot(
    val tasks: Map<Long, RTask> = emptyMap(),
    val blocks: List<RBlock> = emptyList(),
    val goals: List<RGoal> = emptyList(),
    val strategies: List<RStrategy> = emptyList(),
    val comments: List<RComment> = emptyList(),
    val activity: List<RActivity> = emptyList(),
    val chat: List<RChat> = emptyList(),
    val sessions: List<RChatSession> = emptyList(),
    val money: List<RMoney> = emptyList(),
    val moneyState: MoneyState = MoneyState(),
    val playbook: PlaybookState = PlaybookState(),
    val day: DayInfo? = null,
    val nudge: RNudge? = null,
    val stats: StatsInfo? = null,
    val goalComments: List<RGoalComment> = emptyList(),
    val freeTime: List<RFreeTime> = emptyList(),
    val ledger: List<RReward> = emptyList(),
    val pc: PcState = PcState(),
    val appearance: Appearance = Appearance(),
    val pendingOps: Int = 0,
    val startedAt: Map<Long, Long> = emptyMap(),
) {
    val balance: Int get() = ledger.sumOf { if (it.kind == "earn") it.minutes else -it.minutes }
    // a block started and never finished stops being "now" an hour after its end (it's over)
    fun current(now: Long): RBlock? = blocks.firstOrNull { it.status == "active" && ms(it.end_at) + 3_600_000L > now }
        ?: blocks.firstOrNull { it.kind != "routine" && it.status == "planned" && ms(it.start_at) <= now && ms(it.end_at) > now }
    /** A block you paused whose time isn't over: shown as "Paused" with Resume. */
    fun paused(now: Long): RBlock? = blocks.lastOrNull { it.status == "paused" && it.kind != "routine" && ms(it.end_at) > now }
    /** Where the rest of a paused task went (the PC moves it), so Resume can start it now. */
    fun resumeTarget(b: RBlock, now: Long): RBlock? = blocks.firstOrNull { it.task_id == b.task_id && it.id != b.id && it.status == "planned" && ms(it.end_at) > now }
    /** One task's conversation with the AI, oldest first (your unsent messages included). */
    fun thread(taskId: Long): List<RComment> = comments.filter { it.task_id == taskId }.sortedBy { ms(it.created_at) }
    fun goalThread(slug: String): List<RGoalComment> = goalComments.filter { it.goal_slug == slug }.sortedBy { ms(it.created_at) }
    fun openTasks(): List<RTask> = tasks.values.filter { it.status !in setOf("done", "dropped") && !it.practice }
        .sortedWith(compareBy({ it.tier }, { -it.importance }))

    /** Lessons you're working on inside a goal (e.g. one chapter of a course): subtasks of every slot of that goal. */
    fun practiceFor(b: RBlock): List<RTask> = if (b.goal_slug == null) emptyList()
        else tasks.values.filter { it.practice && it.goal_slug == b.goal_slug && it.status !in setOf("done", "dropped") }
        fun upcoming(now: Long): List<RBlock> = blocks.filter { it.kind != "routine" && it.status == "planned" && ms(it.start_at) > now }
}

fun ms(iso: String): Long = OffsetDateTime.parse(iso).toInstant().toEpochMilli()

/** Conversation order. The PC saves your message and its reply in one transaction, so both carry the same time:
 *  break ties by the PC's message number ("chat-<id>"), and keep messages not yet on the PC ("local-…") last. */
val CHAT_ORDER: Comparator<RChat> = compareBy<RChat>({ it.id.startsWith("local-") }, { ms(it.created_at) },
    { it.id.substringAfter("chat-", "").toLongOrNull() ?: Long.MAX_VALUE })

/** Sync history (finished actions) is kept this long, then deleted on sync (same on the PC and Supabase). */
const val HISTORY_DAYS = 7

class Repository(private val ctx: Context) {
    val settings = Settings(ctx)
    private val dao = TempusDb.get(ctx).dao()
    val api = Supabase(settings)  // also used by sync/Live.kt (refresh the session before listening)
    private val device = "${Build.MANUFACTURER} ${Build.MODEL}".take(60)

    val snapshot: Flow<Snapshot> = combine(dao.cacheFlow(), dao.outboxFlow()) { cache, outbox -> build(cache, outbox) }

    // ---------------------------------------------------------------- actions (queued, offline-safe)
    /** "+10 min" from the notification/app: the block ends later here at once; the PC replans around it. */
    suspend fun extend(b: RBlock, minutes: Int = 10) = enqueue("block.extend", buildJsonObject {
        put("block_id", b.id); put("minutes", minutes)
    })

    /** Re-draw everything outside the app (live notification, widgets) from the latest snapshot. */
    suspend fun refreshSurfaces() {
        val snap = snapshot.first()
        publishFocusWindows(snap)
        app.tempus.live.Hub.refresh(ctx, snap)
        app.tempus.live.Reminders.sync(ctx, snap)
        app.tempus.widgets.Widgets.updateAll(ctx)
    }

    suspend fun start(b: RBlock) = enqueue("block.start", buildJsonObject { put("block_id", b.id); put("at", now()) })

    suspend fun pause(b: RBlock, reason: String, resumeMode: String, note: String, startedAt: Long?) {
        val done = startedAt?.let { ((System.currentTimeMillis() - it) / 60000).toInt() } ?: 0
        enqueue("task.pause", buildJsonObject {
            put("task_id", b.task_id); put("block_id", b.id); put("at", now()); put("minutes_done", done)
            put("reason", reason); put("resume_mode", resumeMode); put("note", note)
        })
    }

    suspend fun complete(b: RBlock, difficulty: String, finished: Boolean, startedAt: Long?) {
        val started = startedAt ?: ms(b.start_at)
        val planned = ((ms(b.end_at) - ms(b.start_at)) / 60000).toInt()
        enqueue("task.session", buildJsonObject {
            put("task_id", b.task_id); put("block_id", b.id); put("started_at", Instant.ofEpochMilli(started).toString())
            put("ended_at", now()); put("planned_min", planned); put("difficulty", difficulty); put("finished", finished)
        })
    }

    suspend fun addTask(title: String, minutes: Int, notes: String) =
        enqueue("task.create", buildJsonObject { put("title", title); put("estimate_min", minutes); put("notes", notes) })

    /** The full Add-task form: a time you set (optionally fixed), priority, area and reminder. */
    suspend fun createTask(title: String, notes: String, minutes: Int, startAt: String?, fixed: Boolean, importance: Int,
                           area: String, remindMin: Int?, alarm: Boolean, deadline: String?) =
        enqueue("task.create", buildJsonObject {
            put("title", title); put("notes", notes); put("estimate_min", minutes); put("importance", importance); put("area", area)
            startAt?.let { put("start_at", it) }; put("fixed", fixed && startAt != null); remindMin?.let { put("remind_min", it) }
            put("alarm", alarm); deadline?.let { put("deadline", it) }
        })

    /** "I'm in" on the morning plan. */
    suspend fun acceptDay(summary: String) = enqueue("checkin", buildJsonObject { put("kind", "accept_day"); put("summary", summary.take(200)) })
    suspend fun comment(taskId: Long, body: String) = enqueue("task.comment", buildJsonObject { put("task_id", taskId); put("body", body) })
    suspend fun chooseOption(taskId: Long, commentId: String, key: String) = enqueue("task.option", buildJsonObject {
        put("task_id", taskId); put("comment_id", commentId.removePrefix("pc-").toLong()); put("key", key)
    })
    /** End-of-day review: how it felt, whether the plan helped, quick tags, your words. Reshapes tomorrow. */
    suspend fun reviewDay(rating: Int, helpful: String?, tags: List<String>, note: String) = enqueue("checkin", buildJsonObject {
        put("kind", "review"); put("rating", rating); helpful?.let { put("helpful", it) }; put("note", note)
        put("tags", kotlinx.serialization.json.JsonArray(tags.map { kotlinx.serialization.json.JsonPrimitive(it) }))
    })
    /** Apply (some of) the side bot's proposed changes, or discard them. Nothing changes before this. */
    suspend fun applyChanges(taskId: Long, commentId: String, rows: List<String>?, discard: Boolean) = enqueue("task.apply", buildJsonObject {
        put("task_id", taskId); put("comment_id", commentId.removePrefix("pc-").toLong()); put("discard", discard)
        rows?.let { put("rows", kotlinx.serialization.json.JsonArray(it.map { r -> kotlinx.serialization.json.JsonPrimitive(r) })) }
    })
    /** Your own time / priority / reminder for a task; "fixed" pins it like a meeting and the PC moves the rest. */
    suspend fun updateTask(taskId: Long, notBefore: String?, fixed: Boolean, importance: Int, remindMin: Int?, alarm: Boolean) =
        enqueue("task.update", buildJsonObject {
            put("task_id", taskId); put("not_before", notBefore); put("fixed", fixed && notBefore != null)
            put("importance", importance); put("remind_min", remindMin); put("alarm", alarm)
        })
    suspend fun goalComment(slug: String, body: String) = enqueue("goal.comment", buildJsonObject { put("goal_slug", slug); put("body", body) })
    suspend fun goalApply(slug: String, commentId: String, rows: List<String>?, discard: Boolean) = enqueue("goal.apply", buildJsonObject {
        put("goal_slug", slug); put("comment_id", commentId.removePrefix("g-").toLong()); put("discard", discard)
        rows?.let { put("rows", kotlinx.serialization.json.JsonArray(it.map { r -> kotlinx.serialization.json.JsonPrimitive(r) })) }
    })
    suspend fun goalUpdate(slug: String, start: String?, minutes: Int?, days: List<String>?, status: String?) = enqueue("goal.update", buildJsonObject {
        put("goal_slug", slug); start?.let { put("start", it) }; minutes?.let { put("minutes", it) }; status?.let { put("status", it) }
        days?.let { put("days", kotlinx.serialization.json.JsonArray(it.map { d -> kotlinx.serialization.json.JsonPrimitive(d) })) }
    })
    /** Take one of a free-time nudge's ideas: it lands in that gap. */
    suspend fun useFreeTime(n: RNudge, s: Suggestion) = enqueue("freetime.accept", buildJsonObject {
        put("nudge_id", n.id); put("start_at", maxOf(n.gap_start ?: now(), now())); put("title", s.title); put("minutes", s.minutes)
        put("why", s.why); s.task_id?.let { put("task_id", it) }; s.goal_slug?.let { put("goal_slug", it) }
    })
    /** "Same again tomorrow": copy what you kept from today's offer. */
    suspend fun repeatDay(items: List<RepeatItem>) = enqueue("checkin", buildJsonObject {
        put("kind", "repeat")
        put("items", kotlinx.serialization.json.JsonArray(items.map { json.encodeToJsonElement(RepeatItem.serializer(), it) }))
    })
    /** Not doing this block now, and why (from the alarm, the reminder, or "why didn't it happen?"). The PC's model
     *  reads the reason in the task's conversation and answers there; the plan moves the task. */
    suspend fun skipBlock(blockId: Long?, taskId: Long?, reason: String, note: String = "") = enqueue("block.skip", buildJsonObject {
        blockId?.let { put("block_id", it) }; taskId?.let { put("task_id", it) }; put("reason", reason); put("note", note); put("at", now())
    })
    suspend fun answerNudge(id: Long, action: String) = enqueue("nudge.answer", buildJsonObject { put("nudge_id", id); put("action", action) })
    suspend fun chat(text: String) = enqueue("chat.message", buildJsonObject { put("text", text) })

    /** Log an expense (or income) from the phone; the PC files it and adds a note on what it means. */
    suspend fun addMoney(amount: Double, direction: String, category: String, necessity: String, note: String, day: LocalDate) =
        enqueue("money.add", buildJsonObject {
            put("amount", amount); put("direction", direction); put("category", category); put("necessity", necessity)
            put("note", note); put("occurred_on", day.toString()); put("client_id", UUID.randomUUID().toString().take(12))
        })

    /** Your answer to today's experiment: "ok" | "not_today" (no score) | "not_for_me". */
    suspend fun playbookToday(answer: String) = enqueue("playbook.today", buildJsonObject { put("answer", answer) })
    /** Approve ("active"), switch off ("off") or decline a technique. */
    suspend fun playbookSet(key: String, status: String) = enqueue("playbook.set", buildJsonObject { put("key", key); put("status", status) })

    /** For PC sync: your actions over the last week (older ones are deleted on sync) and where each one is. */
    suspend fun recentOutbox() = withContext(Dispatchers.IO) { dao.recent() }

    /** "Research this task": the PC looks up evidence-based ways to do it well (tips with sources). */
    suspend fun researchTask(taskId: Long) = enqueue("task.research", buildJsonObject { put("task_id", taskId) })

    suspend fun deleteMoney(id: String) = enqueue("money.delete", buildJsonObject { put("id", id) })

    /** Tick a step or save its notes (the PC keeps the same steps; its assistant reads the notes). */
    suspend fun updateChecklist(taskId: Long, items: List<ChecklistItem>) = enqueue("task.update", buildJsonObject {
        put("task_id", taskId)
        put("checklist", json.encodeToJsonElement(kotlinx.serialization.builtins.ListSerializer(ChecklistItem.serializer()), items))
    })

    // ---- the assistant (same as the PC chat; the PC runs it and mirrors the result back)
    /** A conversation about something; tasks and goals reuse theirs, new ones get a client key. */
    fun sessionFor(snap: Snapshot, focusKind: String, focusId: Long? = null): RChatSession =
        (if (focusKind in setOf("task", "goal") && focusId != null) snap.sessions.firstOrNull { it.focus_kind == focusKind && it.focus_id == focusId } else null)
            ?: RChatSession(-System.currentTimeMillis(), "m-${UUID.randomUUID().toString().take(12)}", "New chat", focusKind, focusId,
                if (focusKind == "task") "Task: ${focusId?.let { snap.tasks[it]?.title } ?: ""}" else focusName(focusKind))

    suspend fun assistantSend(cs: RChatSession, text: String, mode: String) = enqueue("assistant.message", buildJsonObject {
        if (cs.id > 0) put("session_id", cs.id)
        cs.client_key?.let { put("client_key", it) }
        put("focus_kind", cs.focus_kind); cs.focus_id?.let { put("focus_id", it) }
        put("text", text); put("mode", mode)
    })

    /** Delete a chat you don't need (feedback, a side question): hidden here now, removed on the PC next sync. */
    suspend fun deleteChat(cs: RChatSession) {
        settings.hiddenChats = (settings.hiddenChats.split(",").filter { it.isNotBlank() } + cs.id.toString()).takeLast(50).joinToString(",")
        assistantOp("delete", cs)
    }

    suspend fun assistantOp(op: String, cs: RChatSession, extra: kotlinx.serialization.json.JsonObjectBuilder.() -> Unit = {}) =
        enqueue("assistant.$op", buildJsonObject {
            if (cs.id > 0) put("session_id", cs.id)
            cs.client_key?.let { put("client_key", it) }
            put("mode", settings.chatMode)
            extra()
        })
    suspend fun answerProposal(messageId: String, accept: Boolean, edited: JsonObject? = null) = enqueue("chat.proposal", buildJsonObject {
        put("message_id", messageId.removePrefix("chat-").toLong()); put("accept", accept); edited?.let { put("proposal", it) }
    })
    suspend fun submitPlan(text: String) = enqueue("plan.submit", buildJsonObject { put("text", text); put("title", text.take(60)) })
    suspend fun answer(strategyId: Long, answers: Map<String, String>) = enqueue("strategy.answer", buildJsonObject {
        put("strategy_id", strategyId); put("answers", buildJsonObject { answers.forEach { (k, v) -> put(k, v) } })
    })
    suspend fun confirm(strategyId: Long, option: String?) = enqueue("strategy.confirm", buildJsonObject {
        put("strategy_id", strategyId); if (option == null) put("reject", true) else put("option", option)
    })
    suspend fun acceptFreeTime(gap: RFreeTime, s: Suggestion) = enqueue("freetime.accept", buildJsonObject {
        put("start_at", gap.start_at); put("title", s.title); put("minutes", minOf(s.minutes, gap.minutes)); put("why", s.why)
        s.task_id?.let { put("task_id", it) }; s.goal_slug?.let { put("goal_slug", it) }
    })

    /** Spend earned minutes: distractions unlock now (offline), the spend syncs to the PC later. */
    suspend fun spend(minutes: Int, reason: String) {
        enqueue("reward.event", buildJsonObject {
            put("id", "spend-${UUID.randomUUID()}"); put("kind", "spend"); put("minutes", minutes); put("reason", reason); put("at", now())
        })
        val base = maxOf(System.currentTimeMillis(), settings.unlockUntil)
        settings.unlockUntil = base + minutes * 60_000L
    }

    private suspend fun enqueue(op: String, payload: JsonObject) = withContext(Dispatchers.IO) {
        dao.enqueue(OutboxOp(UUID.randomUUID().toString(), op, payload.toString(), System.currentTimeMillis()))
    }

    // ---------------------------------------------------------------- sync
    suspend fun signIn(email: String, password: String) = withContext(Dispatchers.IO) { api.signIn(email, password) }

    /** Upload queued actions, learn what the PC did with earlier ones, then refresh the mirror. */
    suspend fun sync() = withContext(Dispatchers.IO) {
        api.ensureSession()
        // one action at a time: one Supabase refuses (e.g. an op it doesn't know yet because its updates weren't
        // pushed) stays queued and is retried later; the others go through and the mirror still loads
        val blocked = mutableListOf<String>()
        for (op in dao.toUpload()) {
            try {
                api.enqueue(op.id, op.op, json.parseToJsonElement(op.payload), device)
                dao.mark(op.id, "UPLOADED", null)
            } catch (e: SupabaseError) {
                when (e.code) {
                    409 -> dao.mark(op.id, "UPLOADED", null) // sent before; the answer just got lost
                    400, 403, 404 -> blocked += op.id
                    else -> throw e
                }
            }
        }
        settings.blockedOps = blocked.joinToString(",")
        dao.pruneHistory(System.currentTimeMillis() - HISTORY_DAYS * 86_400_000L)
        val waiting = dao.awaitingPc().map { it.id }
        if (waiting.isNotEmpty()) {
            api.select("tempus_mobile_outbox", "select=id,status,result&id=in.(${waiting.joinToString(",")})").forEach { row ->
                val r = json.decodeFromJsonElement<RemoteOutbox>(row)
                if (r.status != "pending") dao.mark(r.id, r.status.uppercase(), r.result?.toString())
            }
        }
        val day = 24 * 3600_000L
        val from = Instant.ofEpochMilli(System.currentTimeMillis() - day).toString()
        val tables = mapOf(
            "tempus_tasks" to "select=*", "tempus_blocks" to "select=*&start_at=gte.$from&order=start_at",
            "tempus_goals" to "select=*", "tempus_pending_strategies" to "select=*",
            "tempus_comments" to "select=*&order=created_at.desc&limit=200", "tempus_free_time" to "select=*&order=start_at",
            "tempus_reward_ledger" to "select=*&order=created_at", "tempus_sync_state" to "select=*",
            "tempus_ai_activity" to "select=*&order=created_at.desc&limit=50",
            "tempus_chat" to "select=*&order=created_at",
            "tempus_chat_sessions" to "select=*&order=updated_at.desc",
            "tempus_money" to "select=*&order=occurred_on.desc",
            "tempus_goal_comments" to "select=*&order=created_at",
        )
        // one table at a time: a table the Supabase project doesn't have yet (its updates weren't pushed) is
        // skipped, and everything else still loads
        val missing = mutableListOf<String>()
        for ((t, q) in tables) {
            try {
                val rows = api.select(t, q).map { o -> CacheRow(t, (o["id"] ?: o["slug"] ?: o["key"])!!.jsonPrimitive.content, o.toString()) }
                dao.replaceTable(t, rows)
            } catch (e: SupabaseError) {
                if (e.code == 404 || e.code == 400) missing += t else throw e
            }
        }
        settings.missingTables = missing.joinToString(",")
        dao.prune(System.currentTimeMillis() - 7 * day)
        settings.lastSync = System.currentTimeMillis()
    }

    /** Refresh what the blocker service enforces from the latest snapshot. */
    fun publishFocusWindows(snap: Snapshot) {
        settings.focusWindows = snap.blocks.filter { it.kind == "task" && it.status in setOf("planned", "active") }
            .map { "${if (it.status == "active") minOf(ms(it.start_at), System.currentTimeMillis()) else ms(it.start_at)}|${ms(it.end_at)}|${it.title}" }
            .toSet()
    }

    // ---------------------------------------------------------------- snapshot = mirror + pending overlay
    private fun build(cache: List<CacheRow>, outbox: List<OutboxOp>): Snapshot {
        fun <T> rows(t: String, f: (JsonObject) -> T) = cache.filter { it.tbl == t }.mapNotNull {
            runCatching { f(json.parseToJsonElement(it.json).jsonObject) }.getOrNull()
        }
        // a task must never vanish because of a detail the phone doesn't understand (e.g. a yes/no marker in
        // its "what Tempus knows"): keep readable text entries, drop internal ones, then decode
        val tasks = rows("tempus_tasks") { o ->
            val ctx = (o["context"] as? JsonObject)?.let { c ->
                JsonObject(c.filterKeys { !it.startsWith("_") }.mapValues { (_, v) -> kotlinx.serialization.json.JsonPrimitive(
                    (v as? kotlinx.serialization.json.JsonPrimitive)?.contentOrNull ?: v.toString()) })
            }
            val safe = JsonObject(o + (if (ctx != null) mapOf("context" to ctx) else emptyMap()) +
                (if (o["ai"] != null && o["ai"] !is JsonObject) mapOf("ai" to kotlinx.serialization.json.JsonNull) else emptyMap()))
            json.decodeFromJsonElement<RTask>(safe)
        }.associateBy { it.id }.toMutableMap()
        val blocks = rows("tempus_blocks") { json.decodeFromJsonElement<RBlock>(it) }.toMutableList()
        val ledger = rows("tempus_reward_ledger") { json.decodeFromJsonElement<RReward>(it) }.associateBy { it.id }.toMutableMap()
        val state = rows("tempus_sync_state") { json.decodeFromJsonElement<RSyncState>(it) }
        val pc = state.firstOrNull { it.key == "pc" }
            ?.let { runCatching { json.decodeFromJsonElement<PcState>(it.value) }.getOrNull() } ?: PcState()
        val appearance = state.firstOrNull { it.key == "appearance" }
            ?.let { runCatching { json.decodeFromJsonElement<Appearance>(it.value) }.getOrNull() } ?: Appearance()
        var day = state.firstOrNull { it.key == "day" }?.let { runCatching { json.decodeFromJsonElement<DayInfo>(it.value) }.getOrNull() }
        val stats = state.firstOrNull { it.key == "stats" }?.let { runCatching { json.decodeFromJsonElement<StatsInfo>(it.value) }.getOrNull() }
        var nudge = state.firstOrNull { it.key == "nudge" }?.let { runCatching { json.decodeFromJsonElement<RNudge>(it.value) }.getOrNull() }
        val applied = mutableMapOf<String, String>() // comment id -> "applied" | "discarded" (waiting for the PC)
        val started = mutableMapOf<Long, Long>()
        val comments = rows("tempus_comments") { json.decodeFromJsonElement<RComment>(it) }.toMutableList()
        val chat = rows("tempus_chat") { json.decodeFromJsonElement<RChat>(it) }.sortedWith(CHAT_ORDER).toMutableList()
        val sessions = rows("tempus_chat_sessions") { json.decodeFromJsonElement<RChatSession>(it) }.toMutableList()
        val cardState = mutableMapOf<String, String>() // chat message id -> status shown while the PC works on it
        var playbook = state.firstOrNull { it.key == "playbook" }?.let { runCatching { json.decodeFromJsonElement<PlaybookState>(it.value) }.getOrNull() } ?: PlaybookState()
        val money = rows("tempus_money") { json.decodeFromJsonElement<RMoney>(it) }.toMutableList()
        val moneyState = state.firstOrNull { it.key == "money" }?.let { runCatching { json.decodeFromJsonElement<MoneyState>(it.value) }.getOrNull() } ?: MoneyState()
        val goalComments = rows("tempus_goal_comments") { json.decodeFromJsonElement<RGoalComment>(it) }.toMutableList()
        val goalApplied = mutableMapOf<String, String>()
        val chosen = mutableMapOf<String, String>() // comment id -> option key you tapped (not applied yet)
        val answered = mutableSetOf<String>()
        val pending = outbox.filter { it.state == "LOCAL" || it.state == "UPLOADED" }
        for (op in pending) { // show your actions immediately, before the PC has applied them
            val p = json.parseToJsonElement(op.payload).jsonObject
            val blockId = p["block_id"]?.jsonPrimitive?.longOrNull
            fun setBlock(status: String) { blocks.replaceAll { if (it.id == blockId) it.copy(status = status) else it } }
            when (op.op) {
                "block.start" -> { setBlock("active"); blockId?.let { started[it] = op.createdAt } }
                "block.extend" -> {
                    val add = (p["minutes"]?.jsonPrimitive?.intOrNull ?: 10) * 60_000L
                    blocks.replaceAll { if (it.id == blockId) it.copy(end_at = Instant.ofEpochMilli(ms(it.end_at) + add).toString()) else it }
                }
                "task.pause" -> setBlock("paused")
                "block.skip" -> setBlock("missed")
                "task.session" -> {
                    setBlock("done")
                    val b = blocks.firstOrNull { it.id == blockId }
                    val planned = p["planned_min"]?.jsonPrimitive?.int ?: 0
                    val actual = ((ms(p["ended_at"]!!.jsonPrimitive.content) - ms(p["started_at"]!!.jsonPrimitive.content)) / 60000).toInt()
                    val earn = RewardRules.earned(actual, planned)
                    if (b != null && earn > 0) ledger.putIfAbsent(RewardRules.earnId(b.id),
                        RReward(RewardRules.earnId(b.id), "earn", earn, "Completed a scheduled block", b.task_id, b.id, "phone"))
                    if (p["finished"]?.jsonPrimitive?.content == "true") p["task_id"]?.jsonPrimitive?.longOrNull?.let { id ->
                        tasks[id]?.let { tasks[id] = it.copy(status = "done", remaining_min = 0) }
                    }
                }
                "task.option" -> chosen["pc-${p["comment_id"]!!.jsonPrimitive.content}"] = p["key"]!!.jsonPrimitive.content
                "chat.message" -> chat += RChat("local-${op.id}", "user", p["text"]!!.jsonPrimitive.content, null,
                    Instant.ofEpochMilli(op.createdAt).toString())
                "chat.proposal" -> answered += "chat-${p["message_id"]!!.jsonPrimitive.content}"
                "assistant.message" -> {
                    val sid = p["session_id"]?.jsonPrimitive?.longOrNull
                    val key = p["client_key"]?.jsonPrimitive?.contentOrNull
                    val at = Instant.ofEpochMilli(op.createdAt).toString()
                    chat += RChat("local-${op.id}", "user", p["text"]!!.jsonPrimitive.content, null, at, sid, key,
                        when {
                            op.id in settings.blockedOps.split(",") -> "error: your Supabase needs an update. On the PC: tempus supabase push (kept, sent after)"
                            op.state == "LOCAL" -> "sending"
                            else -> "waiting"
                        })
                    if (sid == null && key != null && sessions.none { it.client_key == key }) {
                        val kind = p["focus_kind"]?.jsonPrimitive?.contentOrNull ?: "general"
                        val fid = p["focus_id"]?.jsonPrimitive?.longOrNull
                        sessions += RChatSession(-op.createdAt, key, "New chat", kind, fid,
                            if (kind == "task") "Task: ${fid?.let { tasks[it]?.title } ?: ""}" else focusName(kind), updated_at = at)
                    }
                }
                "money.add" -> money.add(0, RMoney("local-${op.id}", p["occurred_on"]?.jsonPrimitive?.content ?: LocalDate.now().toString(),
                    p["amount"]!!.jsonPrimitive.double, p["direction"]?.jsonPrimitive?.content ?: "expense",
                    (p["category"]?.jsonPrimitive?.content ?: "other").lowercase(), p["necessity"]?.jsonPrimitive?.content ?: "useful",
                    p["note"]?.jsonPrimitive?.content ?: "", local = true))
                "playbook.today" -> playbook = playbook.copy(today = playbook.today?.copy(
                    answer = if (p["answer"]?.jsonPrimitive?.content == "ok") "ok" else "removed"))
                "playbook.set" -> playbook = playbook.copy(cards = playbook.cards.map {
                    if (it.key == p["key"]?.jsonPrimitive?.content) it.copy(status = p["status"]!!.jsonPrimitive.content) else it })
                "money.delete" -> money.removeAll { it.id == p["id"]?.jsonPrimitive?.content }
                "assistant.undo" -> cardState["chat-${p["message_id"]!!.jsonPrimitive.content}"] = "undoing"
                "assistant.choose" -> answered += "chat-${p["message_id"]!!.jsonPrimitive.content}"
                "assistant.apply", "assistant.discard" -> {
                    val sid = p["session_id"]?.jsonPrimitive?.longOrNull
                    chat.filter { it.session_id == sid && it.card?.status == "pending" }
                        .forEach { cardState[it.id] = if (op.op == "assistant.apply") "applying" else "superseded" }
                }
                "task.apply" -> applied["pc-${p["comment_id"]!!.jsonPrimitive.content}"] =
                    if (p["discard"]?.jsonPrimitive?.content == "true") "discarded" else "applied"
                "nudge.answer" -> if (nudge?.id == p["nudge_id"]?.jsonPrimitive?.longOrNull) nudge = null
                "freetime.accept" -> if (nudge?.id == p["nudge_id"]?.jsonPrimitive?.longOrNull) nudge = null
                "goal.comment" -> goalComments += RGoalComment("local-${op.id}", p["goal_slug"]!!.jsonPrimitive.content,
                    p["body"]!!.jsonPrimitive.content, "mobile", null, Instant.ofEpochMilli(op.createdAt).toString())
                "goal.apply" -> goalApplied["g-${p["comment_id"]!!.jsonPrimitive.content}"] =
                    if (p["discard"]?.jsonPrimitive?.content == "true") "discarded" else "applied"
                "task.update" -> p["task_id"]?.jsonPrimitive?.longOrNull?.let { id ->
                    if (p["checklist"] != null) tasks[id]?.let { t ->
                        tasks[id] = t.copy(checklist = json.decodeFromJsonElement(kotlinx.serialization.builtins.ListSerializer(ChecklistItem.serializer()), p["checklist"]!!))
                    }
                    if (p["not_before"] != null || p["fixed"] != null || p["importance"] != null) tasks[id]?.let { t ->
                        tasks[id] = t.copy(not_before = p["not_before"]?.jsonPrimitive?.contentOrNull,
                            fixed = p["fixed"]?.jsonPrimitive?.booleanOrNull ?: t.fixed,
                            importance = p["importance"]?.jsonPrimitive?.intOrNull ?: t.importance,
                            remind_min = p["remind_min"]?.jsonPrimitive?.intOrNull, alarm = p["alarm"]?.jsonPrimitive?.booleanOrNull ?: t.alarm)
                    }
                }
                "checkin" -> when (p["kind"]?.jsonPrimitive?.content) {
                    "review" -> day = day?.copy(reviewed_today = true)
                    "repeat" -> day = day?.copy(repeat_offer = emptyList())
                }
                "task.comment" -> p["task_id"]?.jsonPrimitive?.longOrNull?.let { id ->
                    comments += RComment("local-${op.id}", id, p["body"]!!.jsonPrimitive.content, "mobile", "pending",
                        Instant.ofEpochMilli(op.createdAt).toString())
                }
                "reward.event" -> {
                    val id = p["id"]!!.jsonPrimitive.content
                    ledger.putIfAbsent(id, RReward(id, p["kind"]!!.jsonPrimitive.content, p["minutes"]?.jsonPrimitive?.intOrNull ?: 0,
                        p["reason"]?.jsonPrimitive?.content ?: "", source = "phone"))
                }
            }
        }
        // a message your PC couldn't run (bad request, unknown chat): show it with the reason and "Try again"
        for (op in outbox.filter { it.op == "assistant.message" && it.state == "REJECTED" && System.currentTimeMillis() - it.createdAt < 24 * 3600_000L }) {
            val p = json.parseToJsonElement(op.payload).jsonObject
            val why = runCatching { json.parseToJsonElement(op.result ?: "{}").jsonObject["error"]?.jsonPrimitive?.content }.getOrNull()
            chat += RChat("local-${op.id}", "user", p["text"]!!.jsonPrimitive.content, null, Instant.ofEpochMilli(op.createdAt).toString(),
                p["session_id"]?.jsonPrimitive?.longOrNull, p["client_key"]?.jsonPrimitive?.contentOrNull, "error: ${why ?: "your PC couldn't run this"}")
        }
        chat.sortWith(CHAT_ORDER)
        return Snapshot(
            tasks = tasks, blocks = blocks.sortedBy { it.start_at },
            goals = rows("tempus_goals") { json.decodeFromJsonElement<RGoal>(it) },
            strategies = rows("tempus_pending_strategies") { json.decodeFromJsonElement<RStrategy>(it) }.sortedBy { it.id },
            comments = comments.map { c ->
                val withPick = chosen[c.id]?.let { k -> c.copy(options = c.options?.map { it.copy(chosen = it.key == k) }) } ?: c
                applied[c.id]?.let { st -> withPick.copy(change_set = withPick.change_set?.copy(status = st)) } ?: withPick
            },
            nudge = nudge, stats = stats,
            goalComments = goalComments.map { c -> goalApplied[c.id]?.let { st -> c.copy(change_set = c.change_set?.copy(status = st)) } ?: c },
            day = day,
            chat = chat.map { m ->
                var c = m.card
                if (m.id in answered && c != null) c = c.copy(answered = true)
                cardState[m.id]?.let { st -> c = c?.copy(status = st) }
                m.copy(card = c)
            },
            sessions = sessions.sortedByDescending { it.updated_at },
            money = money.sortedByDescending { it.occurred_on }, moneyState = moneyState, playbook = playbook,
            activity = rows("tempus_ai_activity") { json.decodeFromJsonElement<RActivity>(it) }.sortedByDescending { it.created_at },
            freeTime = rows("tempus_free_time") { json.decodeFromJsonElement<RFreeTime>(it) }.filter { ms(it.end_at) > System.currentTimeMillis() },
            ledger = ledger.values.sortedBy { it.created_at }, pc = pc, appearance = appearance, pendingOps = pending.size, startedAt = started,
        )
    }

    private fun now() = Instant.now().toString()

    private fun focusName(kind: String) = when (kind) { "day" -> "Plan my day"; "new_task" -> "New task"; "goal" -> "Goal"; else -> "Chat" }

    companion object {
        @Volatile private var instance: Repository? = null
        fun get(ctx: Context) = instance ?: synchronized(this) { instance ?: Repository(ctx.applicationContext).also { instance = it } }
    }
}
