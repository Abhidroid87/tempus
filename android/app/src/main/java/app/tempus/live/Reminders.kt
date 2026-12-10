package app.tempus.live

import android.app.AlarmManager
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.media.AudioAttributes
import android.media.RingtoneManager
import android.os.Build
import android.provider.Settings as SysSettings
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import app.tempus.R
import app.tempus.data.RBlock
import app.tempus.data.Repository
import app.tempus.data.Settings
import app.tempus.data.Snapshot
import app.tempus.data.ms
import app.tempus.rewards.RewardRules
import app.tempus.ui.MainActivity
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
 * Everything Tempus tells you outside the app, on a fixed set of channels (Android freezes a channel's
 * sound once created; you pick each channel's ringtone in system settings, linked from Settings):
 *
 *   block_reminders  DEFAULT  "Deep work in 5 min" with Start now / Snooze 5 (lead from Settings or the task)
 *   block_transitions HIGH    "Time's up: X" with Done / +10 min; "5 min left" (both switchable)
 *   alarms           HIGH     reminders you asked to ring like an alarm (alarm sound)
 *   daily_rituals    DEFAULT  morning "Here's your day. Are you in?" and evening "Wrap up today?"
 *   suggestions      LOW      the AI's free-time ideas (one-tap)
 *   up_next          LOW      ongoing "Next: X at 10:30 · 3/6 done today" (within an hour, always, or off)
 *   active_block     LOW      the running block itself (LiveBlock.kt: Live Update on Android 16)
 *
 * One exact alarm per event, recomputed from the latest snapshot after every change; stale ones are
 * cancelled. Quiet hours keep suggestions and "up next" silent; reminders you set still ring.
 */
object Reminders {
    const val REMIND = "block_reminders"
    const val TRANSITION = "block_transitions"
    const val ALARM = "alarms"
    const val RITUALS = "daily_rituals"
    const val IDEAS = "suggestions"
    const val UP_NEXT = "up_next"
    const val ACTIVE = "active_block"
    private val LEGACY = listOf("reminders", "free_time", "live_block")
    private val HM = DateTimeFormatter.ofPattern("HH:mm").withZone(ZoneId.systemDefault())
    private const val UP_NEXT_ID = 4300

    /** User-facing list for Settings → Notifications (channel id, name, what it's for). */
    val CHANNELS = listOf(
        Triple(REMIND, "Block reminders", "Before each block starts"),
        Triple(TRANSITION, "Block start & end", "5 minutes left, and time's up"),
        Triple(ALARM, "Alarms", "Reminders you asked to ring like an alarm"),
        Triple(RITUALS, "Morning plan & evening review", "Your day, and how it went"),
        Triple(IDEAS, "Suggestions", "Ideas for free time"),
        Triple(UP_NEXT, "Up next", "Your next block, in the notification bar"),
        Triple(ACTIVE, "Active block", "The block you're in, with a countdown"),
    )

    fun channels(ctx: Context) {
        val nm = ctx.getSystemService(NotificationManager::class.java)
        LEGACY.forEach { if (nm.getNotificationChannel(it) != null) nm.deleteNotificationChannel(it) }
        fun make(id: String, name: String, importance: Int, desc: String, setup: NotificationChannel.() -> Unit = {}) {
            if (nm.getNotificationChannel(id) == null) nm.createNotificationChannel(NotificationChannel(id, name, importance).apply { description = desc; setup() })
        }
        val sonification = AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_NOTIFICATION_EVENT)
            .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build()
        make(REMIND, "Block reminders", NotificationManager.IMPORTANCE_DEFAULT, "Before each block starts") {
            setSound(RingtoneManager.getDefaultUri(RingtoneManager.TYPE_NOTIFICATION), sonification); vibrationPattern = longArrayOf(0, 120)
        }
        make(TRANSITION, "Block start & end", NotificationManager.IMPORTANCE_HIGH, "5 minutes left, and time's up") {
            enableVibration(true); vibrationPattern = longArrayOf(0, 180, 120, 180)
        }
        make(ALARM, "Alarms", NotificationManager.IMPORTANCE_HIGH, "Reminders you asked to ring like an alarm") {
            setSound(RingtoneManager.getDefaultUri(RingtoneManager.TYPE_ALARM),
                AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ALARM).setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build())
            enableVibration(true)
        }
        make(RITUALS, "Morning plan & evening review", NotificationManager.IMPORTANCE_DEFAULT, "Your day, and how it went")
        make(IDEAS, "Suggestions", NotificationManager.IMPORTANCE_LOW, "Ideas for free time")
        make(UP_NEXT, "Up next", NotificationManager.IMPORTANCE_LOW, "Your next block, in the notification bar") { setShowBadge(false) }
    }

    /** Opens the system screen where you choose this channel's sound and vibration. */
    fun soundSettings(ctx: Context, channel: String) = ctx.startActivity(
        Intent(SysSettings.ACTION_CHANNEL_NOTIFICATION_SETTINGS).putExtra(SysSettings.EXTRA_APP_PACKAGE, ctx.packageName)
            .putExtra(SysSettings.EXTRA_CHANNEL_ID, channel).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
    )

    // ------------------------------------------------------------------ scheduling
    fun sync(ctx: Context, snap: Snapshot) {
        channels(ctx)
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
            val ringAtStart = s.startAlarm == "all" || (s.startAlarm == "fixed" && t?.fixed == true)
            val doable = b.task_id != null || b.kind == "goal"  // goal slots ring too (they used to be silent)
            if (b.status == "planned" && ringAtStart && doable && start > now) wanted[code + 3] = start to event(ctx, KIND_START, b.id)
            if (b.task_id != null && s.notifyEnding && end - 5 * 60_000L > now && end - start > 15 * 60_000L)
                wanted[code + 1] = end - 5 * 60_000L to event(ctx, KIND_ENDING, b.id)
            if (b.task_id != null && s.notifyEnd && end > now) wanted[code + 2] = end to event(ctx, KIND_END, b.id)
        }
        if (s.rituals) {
            wanted[900_001] = nextAt(s.morningAt) to event(ctx, KIND_MORNING, 0)
            wanted[900_002] = nextAt(s.eveningAt) to event(ctx, KIND_EVENING, 0)
        }
        // keep "up next" fresh: an hour before the next block, and at each block boundary (LiveBlock schedules those)
        snap.upcoming(now).firstOrNull()?.let { nb -> (ms(nb.start_at) - 60 * 60_000L).takeIf { it > now }?.let { wanted[900_003] = it to event(ctx, KIND_REFRESH, 0) } }

        val prefs = ctx.getSharedPreferences("tempus", Context.MODE_PRIVATE)
        val old = (prefs.getString("alarm_codes", "") ?: "").split(",").mapNotNull { it.toIntOrNull() }
        old.filter { it !in wanted }.forEach { am.cancel(PendingIntent.getBroadcast(ctx, it, Intent(ctx, ReminderReceiver::class.java), FLAGS)) }
        val exact = android.os.Build.VERSION.SDK_INT < 31 || am.canScheduleExactAlarms()
        wanted.forEach { (code, v) ->
            val pi = PendingIntent.getBroadcast(ctx, code, v.second, FLAGS)
            if (exact) am.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, v.first, pi) else am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, v.first, pi)
        }
        prefs.edit().putString("alarm_codes", wanted.keys.joinToString(","))
            .putLong("next_alarm_at", wanted.values.minOfOrNull { it.first } ?: 0L).putBoolean("alarms_exact", exact)
            .putInt("alarms_count", wanted.size).apply()
        upNext(ctx, snap, s)
        freeTime(ctx, snap, s)
    }

    private fun nextAt(hhmm: String): Long {
        val t = LocalTime.parse(hhmm)
        var at = LocalDateTime.of(LocalDate.now(), t)
        if (!at.isAfter(LocalDateTime.now())) at = at.plusDays(1)
        return at.atZone(ZoneId.systemDefault()).toInstant().toEpochMilli()
    }

    private fun event(ctx: Context, kind: String, blockId: Long) =
        Intent(ctx, ReminderReceiver::class.java).setAction(kind).putExtra("block_id", blockId)

    // ------------------------------------------------------------------ the notifications
    private fun open(ctx: Context, taskId: Long? = null, chat: String? = null, code: Int = 0) = PendingIntent.getActivity(
        ctx, 6000 + code, Intent(ctx, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
            .apply { taskId?.let { putExtra(MainActivity.EXTRA_TASK, it) }; chat?.let { putExtra(MainActivity.EXTRA_CHAT, it) } }, FLAGS,
    )

    private fun base(ctx: Context, channel: String) = NotificationCompat.Builder(ctx, channel).setSmallIcon(R.drawable.ic_stat_tempus)
        .setColor(0xFF7C5CFC.toInt()).setAutoCancel(true).setVisibility(NotificationCompat.VISIBILITY_PRIVATE)

    private fun post(ctx: Context, id: Int, n: android.app.Notification) {
        if (!LiveBlock.allowed(ctx)) return
        try { NotificationManagerCompat.from(ctx).notify(id, n) } catch (_: SecurityException) {}
    }

    fun fire(ctx: Context, snap: Snapshot, kind: String, blockId: Long) {
        channels(ctx)
        val s = Settings(ctx)
        when (kind) {
            KIND_MORNING -> morning(ctx, snap)
            KIND_EVENING -> evening(ctx, snap)
            KIND_REFRESH -> upNext(ctx, snap, s)
            else -> {
                val b = snap.blocks.firstOrNull { it.id == blockId } ?: return
                val t = b.task_id?.let { snap.tasks[it] }
                when (kind) {
                    KIND_START -> if (b.status == "planned") startAlarm(ctx, b)
                    KIND_REMIND -> remind(ctx, b, t?.alarm == true, t?.fixed == true)
                    KIND_ENDING -> if (b.status in setOf("active", "planned")) post(ctx, 5300 + (b.id % 1000).toInt(),
                        base(ctx, TRANSITION).setContentTitle("5 min left: ${b.title}").setContentText("Wrap up the step you're on.")
                            .setCategory(NotificationCompat.CATEGORY_REMINDER).setTimeoutAfter(6 * 60_000L).setContentIntent(open(ctx, b.task_id)).build())
                    KIND_END -> if (b.status in setOf("active", "planned") && b.task_id != null) {
                        val planned = ((ms(b.end_at) - ms(b.start_at)) / 60000).toInt()
                        val next = snap.upcoming(System.currentTimeMillis()).firstOrNull()
                        post(ctx, 5400 + (b.id % 1000).toInt(), base(ctx, TRANSITION)
                            .setContentTitle("Time's up: ${b.title}")
                            .setContentText("Done? +${RewardRules.earned(planned, planned)} unlock min" + (next?.let { " · next ${it.title} at ${HM.format(Instant.ofEpochMilli(ms(it.start_at)))}" } ?: ""))
                            .setCategory(NotificationCompat.CATEGORY_REMINDER).setContentIntent(open(ctx, b.task_id))
                            .addAction(0, "Done", LiveReceiver.pending(ctx, LiveReceiver.DONE, b.id))
                            .addAction(0, "+10 min", LiveReceiver.pending(ctx, LiveReceiver.EXTEND, b.id)).build())
                    }
                }
            }
        }
    }

    private fun remind(ctx: Context, b: RBlock, alarm: Boolean, fixed: Boolean) {
        val mins = ((ms(b.start_at) - System.currentTimeMillis()) / 60000).coerceAtLeast(0)
        val n = base(ctx, if (alarm) ALARM else REMIND)
            .setContentTitle(if (mins <= 0) "${b.title} starts now" else "${b.title} in $mins min")
            .setContentText("${HM.format(Instant.ofEpochMilli(ms(b.start_at)))}–${HM.format(Instant.ofEpochMilli(ms(b.end_at)))}" + if (fixed) " · fixed" else "")
            .setCategory(if (alarm) NotificationCompat.CATEGORY_ALARM else NotificationCompat.CATEGORY_REMINDER)
            .setPriority(NotificationCompat.PRIORITY_HIGH).setContentIntent(open(ctx, b.task_id, code = b.id.toInt() % 1000))
            .apply { if (b.task_id != null || b.kind == "goal") addAction(0, "Start now", LiveReceiver.pending(ctx, LiveReceiver.START, b.id)) }
            .addAction(0, "Snooze 5 min", PendingIntent.getBroadcast(ctx, 7300 + (b.id % 1000).toInt(), event(ctx, KIND_SNOOZE, b.id), FLAGS))
            .apply { if (alarm) setTimeoutAfter(5 * 60_000L) }
            .build()
        post(ctx, 5000 + (b.id % 1000).toInt(), n)
    }

    /** Block start: a full-screen alarm over whatever you're doing (falls back to a heads-up notification
     *  when Android doesn't allow full-screen alerts for Tempus; Settings links to that permission). */
    private fun startAlarm(ctx: Context, b: RBlock) {
        val full = PendingIntent.getActivity(ctx, 5900 + (b.id % 1000).toInt(), TaskAlarmActivity.intent(ctx, b.id, b.title), FLAGS)
        val n = base(ctx, ALARM).setContentTitle("It's time: ${b.title}")
            .setContentText("${HM.format(Instant.ofEpochMilli(ms(b.start_at)))}–${HM.format(Instant.ofEpochMilli(ms(b.end_at)))} · tap to start")
            .setCategory(NotificationCompat.CATEGORY_ALARM).setPriority(NotificationCompat.PRIORITY_MAX)
            .setFullScreenIntent(full, true).setContentIntent(full).setOngoing(true).setTimeoutAfter(2 * 60_000L)
            .addAction(0, "Start now", LiveReceiver.pending(ctx, LiveReceiver.START, b.id))
            .addAction(0, "Snooze 5 min", PendingIntent.getBroadcast(ctx, 7500 + (b.id % 1000).toInt(), event(ctx, KIND_SNOOZE_START, b.id), FLAGS))
            .build()
        post(ctx, TaskAlarmActivity.NOTIFICATION_ID, n)
    }

    /** "Test alarm": the same full-screen alarm and sound as a real block start, 10 seconds from now. */
    fun testAlarm(ctx: Context) {
        channels(ctx)
        val am = ctx.getSystemService(AlarmManager::class.java)
        val pi = PendingIntent.getBroadcast(ctx, 990_001, Intent(ctx, ReminderReceiver::class.java).setAction(KIND_TEST), FLAGS)
        val at = System.currentTimeMillis() + 10_000
        if (Build.VERSION.SDK_INT < 31 || am.canScheduleExactAlarms()) am.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, pi)
        else am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, pi)
    }

    fun fireTest(ctx: Context) {
        val full = PendingIntent.getActivity(ctx, 5999, TaskAlarmActivity.intent(ctx, -1, "Test alarm: this is how a block start looks"), FLAGS)
        post(ctx, TaskAlarmActivity.NOTIFICATION_ID, base(ctx, ALARM).setContentTitle("Test alarm").setContentText("If this rang, alarms work.")
            .setCategory(NotificationCompat.CATEGORY_ALARM).setPriority(NotificationCompat.PRIORITY_MAX)
            .setFullScreenIntent(full, true).setContentIntent(full).setTimeoutAfter(60_000).build())
    }

    fun canFullScreen(ctx: Context): Boolean = Build.VERSION.SDK_INT < 34 ||
        ctx.getSystemService(NotificationManager::class.java).canUseFullScreenIntent()

    fun snoozeStart(ctx: Context, blockId: Long) {
        NotificationManagerCompat.from(ctx).cancel(TaskAlarmActivity.NOTIFICATION_ID)
        val am = ctx.getSystemService(AlarmManager::class.java)
        val pi = PendingIntent.getBroadcast(ctx, 810_000 + (blockId % 100_000).toInt(), event(ctx, KIND_START, blockId), FLAGS)
        am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, System.currentTimeMillis() + 5 * 60_000L, pi)
    }

    fun snooze(ctx: Context, blockId: Long) {
        NotificationManagerCompat.from(ctx).cancel(5000 + (blockId % 1000).toInt())
        val am = ctx.getSystemService(AlarmManager::class.java)
        val pi = PendingIntent.getBroadcast(ctx, 800_000 + (blockId % 100_000).toInt(), event(ctx, KIND_REMIND, blockId), FLAGS)
        am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, System.currentTimeMillis() + 5 * 60_000L, pi)
    }

    /** Morning: the plan in words, and "are you in?" (I'm in / Adjust in chat). */
    private fun morning(ctx: Context, snap: Snapshot) {
        val d = snap.day ?: return
        if (d.blocks == 0) return
        post(ctx, 5500, base(ctx, RITUALS).setContentTitle("Here's your day. Are you in?")
            .setContentText(d.summary).setStyle(NotificationCompat.BigTextStyle().bigText(d.summary + (d.experiment?.let { "\n🧪 ${it.label}" } ?: "")))
            .setContentIntent(open(ctx)).addAction(0, "I'm in", PendingIntent.getBroadcast(ctx, 7401, Intent(ctx, ReminderReceiver::class.java).setAction(KIND_ACCEPT), FLAGS))
            .addAction(0, "Adjust", open(ctx, chat = "Let's adjust today's plan: ", code = 11)).build())
    }

    /** Evening: how it went, and "same again tomorrow?" when there is something to repeat. */
    private fun evening(ctx: Context, snap: Snapshot) {
        val d = snap.day ?: return
        val done = d.recap?.blocks_done ?: 0; val planned = d.recap?.blocks_planned ?: d.blocks
        val b = base(ctx, RITUALS).setContentTitle("Wrap up today?").setContentText("$done of $planned blocks done. How did it feel?")
            .setContentIntent(open(ctx))
        if (d.repeat_offer.isNotEmpty()) b.addAction(0, "Same tomorrow",
            PendingIntent.getBroadcast(ctx, 7402, Intent(ctx, ReminderReceiver::class.java).setAction(KIND_REPEAT), FLAGS))
        b.addAction(0, "Review", open(ctx, code = 12))
        post(ctx, 5501, b.build())
    }

    /** "Up next" in the bar: next block and today's progress (silent; ongoing only while it's relevant). */
    private fun upNext(ctx: Context, snap: Snapshot, s: Settings) {
        val nm = NotificationManagerCompat.from(ctx)
        val now = System.currentTimeMillis()
        val running = LiveBlock.current(snap, now) != null
        val next = snap.upcoming(now).firstOrNull()
        val show = next != null && !running && s.upNext != "off" && !s.quietNow() &&
            (s.upNext == "always" || ms(next.start_at) - now <= 60 * 60_000L)
        if (!show || next == null || !LiveBlock.allowed(ctx)) { nm.cancel(UP_NEXT_ID); return }
        val today = snap.blocks.filter { it.kind != "routine" && app.tempus.ui.sameDay(ms(it.start_at), now) }
        val done = today.count { it.status == "done" }
        val n = base(ctx, UP_NEXT).setOngoing(true).setAutoCancel(false).setSilent(true).setOnlyAlertOnce(true)
            .setContentTitle("Next: ${next.title}")
            .setContentText("${HM.format(Instant.ofEpochMilli(ms(next.start_at)))} · $done of ${today.size} done today")
            .setWhen(ms(next.start_at)).setShowWhen(true).setUsesChronometer(true).setChronometerCountDown(true)
            .setProgress(today.size.coerceAtLeast(1), done, false)
            .setContentIntent(open(ctx, next.task_id, code = 13))
            .apply { if (next.task_id != null) addAction(0, "Start now", LiveReceiver.pending(ctx, LiveReceiver.START, next.id)) }
            .build()
        try { nm.notify(UP_NEXT_ID, n) } catch (_: SecurityException) {}
    }

    /** The PC noticed you're about to be free: show its ideas once, each one tap away (not in quiet hours). */
    private fun freeTime(ctx: Context, snap: Snapshot, s: Settings) {
        val n = snap.nudge?.takeIf { it.kind in setOf("freetime", "coach", "checkin") } ?: return
        val prefs = ctx.getSharedPreferences("tempus", Context.MODE_PRIVATE)
        if (prefs.getLong("freetime_shown", -1) == n.id || s.quietNow()) return
        val b = base(ctx, IDEAS).setContentTitle(n.message).setContentText(n.suggestions.joinToString(" · ") { it.title }.ifBlank { n.evidence })
            .setPriority(if (n.kind == "checkin") NotificationCompat.PRIORITY_DEFAULT else NotificationCompat.PRIORITY_LOW)
            .setStyle(NotificationCompat.BigTextStyle().bigText(n.suggestions.joinToString("\n") { "• ${it.title} (${it.minutes} min) — ${it.why}" }))
            .setCategory(NotificationCompat.CATEGORY_RECOMMENDATION).setContentIntent(open(ctx, code = 14))
        n.suggestions.take(2).forEachIndexed { i, sg ->
            b.addAction(0, sg.title.take(24), PendingIntent.getBroadcast(ctx, 7100 + i,
                Intent(ctx, ReminderReceiver::class.java).setAction(USE_IDEA).putExtra("nudge_id", n.id).putExtra("index", i), FLAGS))
        }
        if (n.kind == "checkin") b.addAction(0, "Tell Tempus", open(ctx, chat = "Right now I'm ", code = 15))
        post(ctx, 7000, b.build())
        prefs.edit().putLong("freetime_shown", n.id).apply()
    }

    private const val FLAGS = PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
    const val KIND_REMIND = "app.tempus.n.REMIND"
    const val KIND_ENDING = "app.tempus.n.ENDING"
    const val KIND_END = "app.tempus.n.END"
    const val KIND_MORNING = "app.tempus.n.MORNING"
    const val KIND_EVENING = "app.tempus.n.EVENING"
    const val KIND_REFRESH = "app.tempus.n.REFRESH"
    const val KIND_SNOOZE = "app.tempus.n.SNOOZE"
    const val KIND_START = "app.tempus.n.START"
    const val KIND_TEST = "app.tempus.n.TEST"
    const val KIND_SNOOZE_START = "app.tempus.n.SNOOZE_START"
    const val KIND_ACCEPT = "app.tempus.n.ACCEPT"
    const val KIND_REPEAT = "app.tempus.n.REPEAT"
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
                        NotificationManagerCompat.from(ctx).cancel(7000)
                    }
                    Reminders.KIND_SNOOZE -> Reminders.snooze(ctx, block)
                    Reminders.KIND_SNOOZE_START -> Reminders.snoozeStart(ctx, block)
                    Reminders.KIND_TEST -> Reminders.fireTest(ctx)
                    Reminders.KIND_ACCEPT -> {
                        snap.day?.let { repo.acceptDay(it.summary); repo.settings.setFlag("accepted_${it.date}") }
                        NotificationManagerCompat.from(ctx).cancel(5500); app.tempus.sync.SyncWorker.now(ctx)
                    }
                    Reminders.KIND_REPEAT -> {
                        snap.day?.repeat_offer?.takeIf { it.isNotEmpty() }?.let { repo.repeatDay(it) }
                        NotificationManagerCompat.from(ctx).cancel(5501); app.tempus.sync.SyncWorker.now(ctx)
                    }
                    else -> Reminders.fire(ctx, snap, intent.action ?: "", block)
                }
                if (intent.action in setOf(Reminders.KIND_MORNING, Reminders.KIND_EVENING)) Reminders.sync(ctx, snap) // schedule tomorrow's
            } finally {
                pending.finish()
            }
        }
    }
}
