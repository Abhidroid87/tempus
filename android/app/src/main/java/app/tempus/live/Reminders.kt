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
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import app.tempus.R
import app.tempus.data.Repository
import app.tempus.data.Snapshot
import app.tempus.data.ms
import app.tempus.ui.MainActivity
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter

/**
 * Reminders you set on a task ("10 min before", optionally ringing like an alarm) and the AI's
 * free-time suggestions, as phone notifications. Re-synced from the latest snapshot after every change:
 * one exact alarm per upcoming block whose task has a reminder; stale ones are cancelled.
 */
object Reminders {
    private const val QUIET = "reminders"
    private const val LOUD = "alarms"
    private const val IDEAS = "free_time"
    private val HM = DateTimeFormatter.ofPattern("HH:mm").withZone(ZoneId.systemDefault())

    fun channels(ctx: Context) {
        val nm = ctx.getSystemService(NotificationManager::class.java)
        if (nm.getNotificationChannel(QUIET) == null) nm.createNotificationChannel(
            NotificationChannel(QUIET, "Reminders", NotificationManager.IMPORTANCE_HIGH).apply { description = "Before tasks and meetings" })
        if (nm.getNotificationChannel(LOUD) == null) nm.createNotificationChannel(
            NotificationChannel(LOUD, "Alarms", NotificationManager.IMPORTANCE_HIGH).apply {
                description = "Reminders you asked to ring like an alarm"
                setSound(RingtoneManager.getDefaultUri(RingtoneManager.TYPE_ALARM),
                    AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ALARM).setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build())
                enableVibration(true)
            })
        if (nm.getNotificationChannel(IDEAS) == null) nm.createNotificationChannel(
            NotificationChannel(IDEAS, "Free-time ideas", NotificationManager.IMPORTANCE_DEFAULT).apply { description = "When you're about to be free" })
    }

    fun sync(ctx: Context, snap: Snapshot) {
        val am = ctx.getSystemService(AlarmManager::class.java)
        val prefs = ctx.getSharedPreferences("tempus", Context.MODE_PRIVATE)
        val now = System.currentTimeMillis()
        val wanted = mutableMapOf<Long, Long>() // block id -> fire at
        for (b in snap.blocks) {
            val t = b.task_id?.let { snap.tasks[it] } ?: continue
            val before = t.remind_min ?: continue
            if (b.status != "planned") continue
            val at = ms(b.start_at) - before * 60_000L
            if (at > now) wanted[b.id] = at
        }
        val old = (prefs.getString("reminder_ids", "") ?: "").split(",").mapNotNull { it.toLongOrNull() }
        old.filter { it !in wanted }.forEach { am.cancel(pending(ctx, it)) }
        val exact = android.os.Build.VERSION.SDK_INT < 31 || am.canScheduleExactAlarms()
        wanted.forEach { (id, at) ->
            if (exact) am.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, pending(ctx, id))
            else am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, pending(ctx, id))
        }
        prefs.edit().putString("reminder_ids", wanted.keys.joinToString(",")).apply()
        freeTime(ctx, snap)
    }

    private fun pending(ctx: Context, blockId: Long) = PendingIntent.getBroadcast(ctx, (blockId % Int.MAX_VALUE).toInt(),
        Intent(ctx, ReminderReceiver::class.java).putExtra("block_id", blockId), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)

    fun fire(ctx: Context, snap: Snapshot, blockId: Long) {
        if (!LiveBlock.allowed(ctx)) return
        channels(ctx)
        val b = snap.blocks.firstOrNull { it.id == blockId } ?: return
        val t = b.task_id?.let { snap.tasks[it] } ?: return
        val mins = ((ms(b.start_at) - System.currentTimeMillis()) / 60000).coerceAtLeast(0)
        val open = PendingIntent.getActivity(ctx, blockId.toInt(), Intent(ctx, MainActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP).putExtra(MainActivity.EXTRA_TASK, t.id),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val n = NotificationCompat.Builder(ctx, if (t.alarm) LOUD else QUIET)
            .setSmallIcon(R.drawable.ic_stat_tempus)
            .setContentTitle(if (mins <= 0) "${t.title} starts now" else "${t.title} in $mins min")
            .setContentText("${HM.format(Instant.ofEpochMilli(ms(b.start_at)))}–${HM.format(Instant.ofEpochMilli(ms(b.end_at)))}" +
                (if (t.fixed) " · fixed" else ""))
            .setCategory(if (t.alarm) NotificationCompat.CATEGORY_ALARM else NotificationCompat.CATEGORY_REMINDER)
            .setPriority(NotificationCompat.PRIORITY_HIGH).setAutoCancel(true).setContentIntent(open)
            .apply { if (t.alarm) setOngoing(false).setTimeoutAfter(5 * 60_000L) }
            .build()
        try { NotificationManagerCompat.from(ctx).notify(5000 + (blockId % 10000).toInt(), n) } catch (_: SecurityException) {}
    }

    /** The PC noticed you're about to be free: show its ideas once, each one tap away. */
    private fun freeTime(ctx: Context, snap: Snapshot) {
        val n = snap.nudge?.takeIf { it.kind == "freetime" && it.suggestions.isNotEmpty() } ?: return
        val prefs = ctx.getSharedPreferences("tempus", Context.MODE_PRIVATE)
        if (prefs.getLong("freetime_shown", -1) == n.id || !LiveBlock.allowed(ctx)) return
        channels(ctx)
        val b = NotificationCompat.Builder(ctx, IDEAS).setSmallIcon(R.drawable.ic_stat_tempus)
            .setContentTitle(n.message).setContentText(n.suggestions.joinToString(" · ") { it.title })
            .setStyle(NotificationCompat.BigTextStyle().bigText(n.suggestions.joinToString("\n") { "• ${it.title} (${it.minutes} min)" }))
            .setAutoCancel(true)
            .setContentIntent(PendingIntent.getActivity(ctx, 7001, Intent(ctx, MainActivity::class.java)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP), PendingIntent.FLAG_IMMUTABLE))
        n.suggestions.take(2).forEachIndexed { i, s ->
            b.addAction(0, s.title.take(24), PendingIntent.getBroadcast(ctx, 7100 + i,
                Intent(ctx, ReminderReceiver::class.java).setAction(USE_IDEA).putExtra("nudge_id", n.id).putExtra("index", i),
                PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT))
        }
        try { NotificationManagerCompat.from(ctx).notify(7000, b.build()) } catch (_: SecurityException) { return }
        prefs.edit().putLong("freetime_shown", n.id).apply()
    }

    const val USE_IDEA = "app.tempus.live.USE_IDEA"
}

class ReminderReceiver : BroadcastReceiver() {
    override fun onReceive(ctx: Context, intent: Intent) {
        val pending = goAsync()
        CoroutineScope(Dispatchers.IO).launch {
            try {
                val repo = Repository.get(ctx)
                val snap = repo.snapshot.first()
                if (intent.action == Reminders.USE_IDEA) {
                    val n = snap.nudge
                    val i = intent.getIntExtra("index", 0)
                    if (n != null && n.id == intent.getLongExtra("nudge_id", -1) && i < n.suggestions.size) {
                        repo.useFreeTime(n, n.suggestions[i])
                        app.tempus.sync.SyncWorker.now(ctx)
                    }
                    NotificationManagerCompat.from(ctx).cancel(7000)
                } else {
                    Reminders.fire(ctx, snap, intent.getLongExtra("block_id", -1))
                }
            } finally {
                pending.finish()
            }
        }
    }
}
