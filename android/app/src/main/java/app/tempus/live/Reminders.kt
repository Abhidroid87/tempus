package app.tempus.live

import android.app.AlarmManager
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import app.tempus.R
import app.tempus.data.RBlock
import app.tempus.data.Repository
import app.tempus.data.Settings
import app.tempus.data.Snapshot
import app.tempus.data.ms
import app.tempus.rewards.RewardRules
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import java.time.Instant
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter

/**
 * When Tempus speaks up, all on the phone (so it works with the PC off: blocks, the day plan and the free
 * time the PC planned are already synced here). Each moment is one exact alarm, recomputed after every change:
 *
 *   reminder   "Deep work in 5 min" (lead from Settings or the task)      → the Tempus notification (Hub)
 *   start      full-screen "It's time" with your alarm sound            → same notification id, Alarm channel
 *   ending     "5 min left"; end: "Time's up" with Done / +10 min      → Hub
 *   free       a gap the PC planned starts: its ideas, one tap each      → Hub
 *   morning / evening   your plan ("are you in?") and "wrap up today?" → Hub
 *
 * Quiet hours keep free time and ideas silent; reminders you set still sound.
 */
object Reminders {
    private val HM = DateTimeFormatter.ofPattern("h:mm a").withZone(ZoneId.systemDefault())
    private const val FLAGS = PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT

    // colours of the alert badges (TigerBeetle signal palette)
    private const val CYAN = 0xFF8AE8FF.toInt()
    private const val YELLOW = 0xFFFFEF5C.toInt()
    private const val CORAL = 0xFFF16153.toInt()
    private const val ORANGE = 0xFFFFA55C.toInt()
    private const val VIOLET = 0xFF9E8CFC.toInt()
    private const val GREEN = 0xFF93FDB5.toInt()
    private const val PINK = 0xFFFF639C.toInt()

    // ------------------------------------------------------------------ scheduling
    fun sync(ctx: Context, snap: Snapshot) {
        Hub.channels(ctx)
        val s = Settings(ctx)
        val am = ctx.getSystemService(AlarmManager::class.java)
        val now = System.currentTimeMillis()
        val wanted = mutableMapOf<Int, Pair<Long, Intent>>() // request code -> (time, intent)
        for (b in snap.blocks) {
            if (b.kind == "routine" || b.status !in setOf("planned", "active")) continue
            val t = b.task_id?.let { snap.tasks[it] }
            val start = ms(b.start_at); val end = ms(b.end_at)
            val code = (b.id % 100_000).toInt() * 8
            val lead = t?.remind_min ?: s.leadMin
            if (b.status == "planned" && lead != null && start - lead * 60_000L > now)
                wanted[code] = start - lead * 60_000L to event(ctx, KIND_REMIND, b.id)
            val ringAtStart = s.startAlarm == "all" || (s.startAlarm == "fixed" && t?.fixed == true) || t?.alarm == true
            val doable = b.task_id != null || b.kind == "goal"
            if (b.status == "planned" && ringAtStart && doable && start > now) wanted[code + 3] = start to event(ctx, KIND_START, b.id)
            if (b.task_id != null && s.notifyEnding && end - 5 * 60_000L > now && end - start > 15 * 60_000L)
                wanted[code + 1] = end - 5 * 60_000L to event(ctx, KIND_ENDING, b.id)
            if (b.task_id != null && s.notifyEnd && end > now) wanted[code + 2] = end to event(ctx, KIND_END, b.id)
        }
        // free time the PC planned (with its ideas), even when the PC is off now
        if (s.notifyFree) snap.freeTime.filter { ms(it.start_at) > now && ms(it.start_at) - now < 14 * 3_600_000L && it.minutes >= 30 }
            .take(6).forEachIndexed { i, g -> wanted[880_000 + i] = ms(g.start_at) to event(ctx, KIND_FREE, 0).putExtra("gap", g.id) }
        if (s.rituals) {
            wanted[900_001] = nextAt(s.morningAt) to event(ctx, KIND_MORNING, 0)
            wanted[900_002] = nextAt(s.eveningAt) to event(ctx, KIND_EVENING, 0)
        }

        val prefs = ctx.getSharedPreferences("tempus", Context.MODE_PRIVATE)
        val old = (prefs.getString("alarm_codes", "") ?: "").split(",").mapNotNull { it.toIntOrNull() }
        old.filter { it !in wanted }.forEach { am.cancel(PendingIntent.getBroadcast(ctx, it, Intent(ctx, ReminderReceiver::class.java), FLAGS)) }
        val exact = Build.VERSION.SDK_INT < 31 || am.canScheduleExactAlarms()
        wanted.forEach { (code, v) ->
            val pi = PendingIntent.getBroadcast(ctx, code, v.second, FLAGS)
            if (exact) am.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, v.first, pi) else am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, v.first, pi)
        }
        prefs.edit().putString("alarm_codes", wanted.keys.joinToString(","))
            .putLong("next_alarm_at", wanted.values.minOfOrNull { it.first } ?: 0L).putBoolean("alarms_exact", exact)
            .putInt("alarms_count", wanted.size).apply()
        idea(ctx, snap, s)
    }

    private fun nextAt(hhmm: String): Long {
        val t = LocalTime.parse(hhmm)
        var at = LocalDateTime.of(LocalDate.now(), t)
        if (!at.isAfter(LocalDateTime.now())) at = at.plusDays(1)
        return at.atZone(ZoneId.systemDefault()).toInstant().toEpochMilli()
    }

    private fun event(ctx: Context, kind: String, blockId: Long) =
        Intent(ctx, ReminderReceiver::class.java).setAction(kind).putExtra("block_id", blockId)

    private fun span(b: RBlock) = "${HM.format(Instant.ofEpochMilli(ms(b.start_at)))}–${HM.format(Instant.ofEpochMilli(ms(b.end_at)))}"

    // ------------------------------------------------------------------ the moments
    fun fire(ctx: Context, snap: Snapshot, kind: String, blockId: Long, gapId: String = "") {
        Hub.channels(ctx)
        val now = System.currentTimeMillis()
        when (kind) {
            KIND_MORNING -> snap.day?.takeIf { it.blocks > 0 }?.let { d ->
                Hub.alert(ctx, snap, Hub.Event("morning", "☀", "Here's your day. Are you in?", d.summary + (d.experiment?.let { " · 🧪 ${it.label}" } ?: ""),
                    now + 3 * 3_600_000L, color = ORANGE))
            }
            KIND_EVENING -> snap.day?.let { d ->
                val done = d.recap?.blocks_done ?: 0; val planned = d.recap?.blocks_planned ?: d.blocks
                Hub.alert(ctx, snap, Hub.Event("evening", "🌙", "Wrap up today?", "$done of $planned blocks done. How did it feel?",
                    now + 3 * 3_600_000L, color = VIOLET))
            }
            KIND_FREE -> {
                val g = snap.freeTime.firstOrNull { it.id == gapId } ?: return
                if (Hub.current(snap, now) != null || ms(g.end_at) <= now) return
                val ideas = g.suggestions.take(3).joinToString(" · ") { "${it.title} (${it.minutes}m)" }
                Hub.alert(ctx, snap, Hub.Event("free", "🌿", "You're free until ${HM.format(Instant.ofEpochMilli(ms(g.end_at)))}",
                    ideas.ifBlank { "${g.minutes} min with nothing planned" }, minOf(ms(g.end_at), now + 45 * 60_000L), gapId = g.id, color = GREEN))
            }
            else -> {
                val b = snap.blocks.firstOrNull { it.id == blockId } ?: return
                val t = b.task_id?.let { snap.tasks[it] }
                when (kind) {
                    KIND_START -> if (b.status == "planned") startAlarm(ctx, b)
                    KIND_REMIND -> if (b.status == "planned") {
                        val mins = ((ms(b.start_at) - now) / 60000).coerceAtLeast(0)
                        Hub.alert(ctx, snap, Hub.Event("remind", "⏰", if (mins <= 0) "${b.title} starts now" else "${b.title} in $mins min",
                            span(b) + if (t?.fixed == true) " · fixed" else "", ms(b.start_at) + 5 * 60_000L, blockId = b.id, color = CYAN), strong = true)
                    }
                    KIND_ENDING -> if (b.status in setOf("active", "planned")) Hub.alert(ctx, snap,
                        Hub.Event("ending", "⏳", "5 min left: ${b.title}", "Wrap up the step you're on.", now + 6 * 60_000L, blockId = b.id, color = YELLOW))
                    KIND_END -> if (b.status in setOf("active", "planned") && b.task_id != null) {
                        val planned = ((ms(b.end_at) - ms(b.start_at)) / 60000).toInt()
                        val next = snap.upcoming(now).firstOrNull()
                        Hub.alert(ctx, snap, Hub.Event("end", "🔔", "Time's up: ${b.title}",
                            "Done? +${RewardRules.earned(planned, planned)} unlock min" + (next?.let { " · next ${it.title} at ${HM.format(Instant.ofEpochMilli(ms(it.start_at)))}" } ?: ""),
                            now + 30 * 60_000L, blockId = b.id, color = CORAL), strong = true)
                    }
                }
            }
        }
    }

    /** The PC noticed something (free time now, a check-in): once per nudge, silent in quiet hours. */
    private fun idea(ctx: Context, snap: Snapshot, s: Settings) {
        val n = snap.nudge?.takeIf { it.kind in setOf("freetime", "coach", "checkin", "why") } ?: return
        val prefs = ctx.getSharedPreferences("tempus", Context.MODE_PRIVATE)
        if (prefs.getLong("freetime_shown", -1) == n.id) return
        prefs.edit().putLong("freetime_shown", n.id).apply()
        if (s.quietNow()) return
        if (n.kind == "why") {  // a planned task passed without starting: Tempus asks what happened
            Hub.alert(ctx, snap, Hub.Event("why", "💬", n.message, "It was ${n.evidence}. Tap a reason, or reply in the chat.",
                System.currentTimeMillis() + 3 * 3_600_000L, blockId = n.block_id ?: 0, color = VIOLET))
            return
        }
        Hub.alert(ctx, snap, Hub.Event("idea", if (n.kind == "checkin") "💬" else "💡", n.message,
            n.suggestions.joinToString(" · ") { it.title }.ifBlank { n.evidence }, System.currentTimeMillis() + 60 * 60_000L, color = PINK))
    }

    /** Block start: full screen over whatever you're doing, ringing the alarm sound you picked (once: the
     *  channel is silent and Sound won't start twice). When Android shows it as a banner instead (phone in use),
     *  the sound still plays; Start / Snooze / swiping it stops it. */
    private fun startAlarm(ctx: Context, b: RBlock) {
        val full = PendingIntent.getActivity(ctx, 5900 + (b.id % 1000).toInt(), TaskAlarmActivity.intent(ctx, b.id, b.title), FLAGS)
        val n = NotificationCompat.Builder(ctx, Hub.ALARM_CHANNEL).setSmallIcon(R.drawable.ic_stat_tempus)
            .setContentTitle("⏰  It's time: ${b.title}").setContentText("${span(b)} · tap to start")
            .setCategory(NotificationCompat.CATEGORY_ALARM).setPriority(NotificationCompat.PRIORITY_MAX)
            .setFullScreenIntent(full, true).setContentIntent(full).setOngoing(true).setSilent(true)
            .setDeleteIntent(PendingIntent.getBroadcast(ctx, 7700, Intent(ctx, ReminderReceiver::class.java).setAction(STOP_SOUND), FLAGS))
            .addAction(0, "Start now", LiveReceiver.pending(ctx, LiveReceiver.START, b.id))
            .addAction(0, "Snooze 5 min", PendingIntent.getBroadcast(ctx, 7500 + (b.id % 1000).toInt(), event(ctx, KIND_SNOOZE_START, b.id), FLAGS))
            // always a way to silence it, even when Android shows a banner instead of the full screen
            .addAction(0, "Stop", PendingIntent.getBroadcast(ctx, 7702, Intent(ctx, ReminderReceiver::class.java).setAction(STOP_SOUND), FLAGS))
            .build()
        if (!Hub.allowed(ctx)) return
        Sound.startAlarm(ctx, b.id, b.title)
        try { NotificationManagerCompat.from(ctx).notify(Hub.ID, n) } catch (_: SecurityException) {}
        // when it stops ringing by itself (2 min), the Tempus notification comes back
        ctx.getSystemService(AlarmManager::class.java).setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP,
            System.currentTimeMillis() + 125_000, LiveReceiver.pending(ctx, LiveReceiver.REFRESH, 0))
    }

    /** "Test alarm": the same full-screen alarm and sound as a real block start, 10 seconds from now. */
    fun testAlarm(ctx: Context) {
        Hub.channels(ctx)
        val am = ctx.getSystemService(AlarmManager::class.java)
        val pi = PendingIntent.getBroadcast(ctx, 990_001, Intent(ctx, ReminderReceiver::class.java).setAction(KIND_TEST), FLAGS)
        val at = System.currentTimeMillis() + 10_000
        if (Build.VERSION.SDK_INT < 31 || am.canScheduleExactAlarms()) am.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, pi)
        else am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, pi)
    }

    fun fireTest(ctx: Context) {
        val full = PendingIntent.getActivity(ctx, 5999, TaskAlarmActivity.intent(ctx, -1, "Test alarm: this is how a block start looks"), FLAGS)
        if (!Hub.allowed(ctx)) return
        Sound.startAlarm(ctx, -1, "Test alarm")
        try {
            NotificationManagerCompat.from(ctx).notify(Hub.ID, NotificationCompat.Builder(ctx, Hub.ALARM_CHANNEL).setSmallIcon(R.drawable.ic_stat_tempus)
                .setContentTitle("⏰  Test alarm").setContentText("If this rang once, alarms work.")
                .addAction(0, "Stop", PendingIntent.getBroadcast(ctx, 7703, Intent(ctx, ReminderReceiver::class.java).setAction(STOP_SOUND), FLAGS))
                .setCategory(NotificationCompat.CATEGORY_ALARM).setPriority(NotificationCompat.PRIORITY_MAX).setSilent(true)
                .setDeleteIntent(PendingIntent.getBroadcast(ctx, 7701, Intent(ctx, ReminderReceiver::class.java).setAction(STOP_SOUND), FLAGS))
                .setFullScreenIntent(full, true).setContentIntent(full).build())
        } catch (_: SecurityException) {}
    }

    fun canFullScreen(ctx: Context): Boolean = Build.VERSION.SDK_INT < 34 ||
        ctx.getSystemService(NotificationManager::class.java).canUseFullScreenIntent()

    fun snoozeStart(ctx: Context, blockId: Long) {
        Sound.stopAlarm()
        val am = ctx.getSystemService(AlarmManager::class.java)
        val pi = PendingIntent.getBroadcast(ctx, 810_000 + (blockId % 100_000).toInt(), event(ctx, KIND_START, blockId), FLAGS)
        am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, System.currentTimeMillis() + 5 * 60_000L, pi)
    }

    fun snooze(ctx: Context, blockId: Long) {
        Hub.clearEvent(ctx, "remind")
        val am = ctx.getSystemService(AlarmManager::class.java)
        val pi = PendingIntent.getBroadcast(ctx, 800_000 + (blockId % 100_000).toInt(), event(ctx, KIND_REMIND, blockId), FLAGS)
        am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, System.currentTimeMillis() + 5 * 60_000L, pi)
    }

    const val KIND_REMIND = "app.tempus.n.REMIND"
    const val KIND_ENDING = "app.tempus.n.ENDING"
    const val KIND_END = "app.tempus.n.END"
    const val KIND_MORNING = "app.tempus.n.MORNING"
    const val KIND_EVENING = "app.tempus.n.EVENING"
    const val KIND_FREE = "app.tempus.n.FREE"
    const val KIND_SNOOZE = "app.tempus.n.SNOOZE"
    const val KIND_START = "app.tempus.n.START"
    const val KIND_TEST = "app.tempus.n.TEST"
    const val KIND_SNOOZE_START = "app.tempus.n.SNOOZE_START"
    const val KIND_ACCEPT = "app.tempus.n.ACCEPT"
    const val KIND_REPEAT = "app.tempus.n.REPEAT"
    const val DISMISS = "app.tempus.n.DISMISS"
    const val STOP_SOUND = "app.tempus.n.STOP_SOUND"
    const val FREE_USE = "app.tempus.n.FREE_USE"
    const val WHY = "app.tempus.n.WHY"
    const val USE_IDEA = "app.tempus.live.USE_IDEA"
}

class ReminderReceiver : BroadcastReceiver() {
    override fun onReceive(ctx: Context, intent: Intent) {
        val pending = goAsync()
        CoroutineScope(Dispatchers.IO).launch {
            try {
                val repo = Repository.get(ctx)
                val snap = repo.snapshot.first()
                val block = intent.getLongExtra("block_id", -1)
                when (intent.action) {
                    Reminders.USE_IDEA -> {
                        val n = snap.nudge; val i = intent.getIntExtra("index", 0)
                        if (n != null && n.id == intent.getLongExtra("nudge_id", -1) && i < n.suggestions.size) {
                            repo.useFreeTime(n, n.suggestions[i]); app.tempus.sync.SyncWorker.now(ctx)
                        }
                        Hub.clearEvent(ctx)
                    }
                    Reminders.FREE_USE -> {
                        val g = snap.freeTime.firstOrNull { it.id == intent.getStringExtra("gap") }; val i = intent.getIntExtra("index", 0)
                        if (g != null && i < g.suggestions.size) { repo.acceptFreeTime(g, g.suggestions[i]); app.tempus.sync.SyncWorker.now(ctx) }
                        Hub.clearEvent(ctx)
                    }
                    Reminders.DISMISS -> Hub.clearEvent(ctx)
                    Reminders.WHY -> {
                        val bid = block.takeIf { it > 0 }
                        repo.skipBlock(bid, snap.blocks.firstOrNull { it.id == bid }?.task_id ?: snap.nudge?.task_id,
                            intent.getStringExtra("reason") ?: "other")
                        Hub.clearEvent(ctx); app.tempus.sync.SyncWorker.now(ctx)
                    }
                    Reminders.STOP_SOUND -> Sound.stopAlarm()
                    Reminders.KIND_SNOOZE -> Reminders.snooze(ctx, block)
                    Reminders.KIND_SNOOZE_START -> Reminders.snoozeStart(ctx, block)
                    Reminders.KIND_TEST -> Reminders.fireTest(ctx)
                    Reminders.KIND_ACCEPT -> {
                        snap.day?.let { repo.acceptDay(it.summary); repo.settings.setFlag("accepted_${it.date}") }
                        Hub.clearEvent(ctx); app.tempus.sync.SyncWorker.now(ctx)
                    }
                    Reminders.KIND_REPEAT -> {
                        snap.day?.repeat_offer?.takeIf { it.isNotEmpty() }?.let { repo.repeatDay(it) }
                        Hub.clearEvent(ctx); app.tempus.sync.SyncWorker.now(ctx)
                    }
                    else -> Reminders.fire(ctx, snap, intent.action ?: "", block, intent.getStringExtra("gap") ?: "")
                }
                if (intent.action in setOf(Reminders.KIND_MORNING, Reminders.KIND_EVENING)) Reminders.sync(ctx, snap) // schedule tomorrow's
                if (intent.action !in setOf(Reminders.KIND_START, Reminders.KIND_TEST)) Hub.refresh(ctx, repo.snapshot.first())
            } finally {
                pending.finish()
            }
        }
    }
}
