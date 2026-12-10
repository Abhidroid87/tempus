package app.tempus.live

import android.Manifest
import android.app.AlarmManager
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import app.tempus.R
import app.tempus.data.RBlock
import app.tempus.data.Snapshot
import app.tempus.data.ms
import app.tempus.ui.Areas
import app.tempus.ui.MainActivity

/**
 * The running block as an ongoing notification: a countdown to the block's end, progress through it,
 * the next unfinished subtask, and Done / Pause / +10 min right in the shade.
 *
 * Android 16+: a Live Update (promoted ongoing notification): status-bar countdown chip and a
 * Notification.ProgressStyle bar with one coloured segment per subtask and a milestone point at
 * each subtask boundary. Android 13-15 (or when the user turns Live Updates off): the classic
 * ongoing notification with a countdown and a plain progress bar. Same actions on both.
 * Alarms at block boundaries re-draw it, so it appears and disappears even when the app is closed.
 */
object LiveBlock {
    private const val CHANNEL = Reminders.ACTIVE
    private const val ID = 4201

    fun ensureChannel(ctx: Context) {
        val nm = ctx.getSystemService(NotificationManager::class.java)
        if (nm.getNotificationChannel(CHANNEL) == null) {
            nm.createNotificationChannel(NotificationChannel(CHANNEL, "Active block", NotificationManager.IMPORTANCE_LOW).apply {
                description = "Shows the block you're in, with Done, Pause and +10 min"
                setShowBadge(false)
            })
        }
    }

    fun allowed(ctx: Context) = Build.VERSION.SDK_INT < 33 ||
        ContextCompat.checkSelfPermission(ctx, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED

    fun current(snap: Snapshot, now: Long = System.currentTimeMillis()): RBlock? = snap.current(now)?.takeIf { it.kind != "routine" }

    fun refresh(ctx: Context, snap: Snapshot) {
        val now = System.currentTimeMillis()
        scheduleNext(ctx, snap, now)
        val nm = NotificationManagerCompat.from(ctx)
        val b = current(snap, now) ?: snap.paused(now)
        if (b == null || !allowed(ctx)) { nm.cancel(ID); NowPlaying.release(); return }
        ensureChannel(ctx)
        val task = b.task_id?.let { snap.tasks[it] }
        val start = snap.startedAt[b.id] ?: ms(b.start_at)
        val end = ms(b.end_at)
        val total = ((end - start) / 60000).toInt().coerceAtLeast(1)
        val done = ((now - start) / 60000).toInt().coerceIn(0, total)
        val nextStep = task?.checklist?.firstOrNull { !it.done }?.title
        val steps = task?.checklist.orEmpty()
        val text = buildString {
            append(when (b.status) { "active" -> "In progress"; "paused" -> "Paused"; else -> "Starts now" })
            nextStep?.let { append(" · next: $it") }
            if (steps.isNotEmpty()) append(" · ${steps.count { it.done }}/${steps.size} steps")
        }
        val open = PendingIntent.getActivity(ctx, 0, Intent(ctx, MainActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
            .apply { b.task_id?.let { putExtra(MainActivity.EXTRA_TASK, it) } }, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val n = NotificationCompat.Builder(ctx, CHANNEL)
            .setSmallIcon(R.drawable.ic_stat_tempus)
            .setContentTitle(b.title)
            .setContentText(text)
            .setSubText(Areas.labels[task?.area ?: b.area])
            .setColor(Areas.color(task?.area ?: b.area).let { android.graphics.Color.argb((it.alpha * 255).toInt(), (it.red * 255).toInt(), (it.green * 255).toInt(), (it.blue * 255).toInt()) })
            .setOngoing(true).setOnlyAlertOnce(true).setSilent(true)
            .setCategory(NotificationCompat.CATEGORY_PROGRESS)
            .setVisibility(NotificationCompat.VISIBILITY_PUBLIC)
            .setWhen(end).setShowWhen(true).setUsesChronometer(true).setChronometerCountDown(true) // ticking countdown
            .setProgress(total, done, false)
            .setContentIntent(open)
        if (b.task_id != null) {
            if (b.status == "planned") n.addAction(0, "Start", LiveReceiver.pending(ctx, LiveReceiver.START, b.id))
            n.addAction(0, "Done", LiveReceiver.pending(ctx, LiveReceiver.DONE, b.id))
            if (b.status == "active") n.addAction(0, "Pause", LiveReceiver.pending(ctx, LiveReceiver.PAUSE, b.id))
            n.addAction(0, "+10 min", LiveReceiver.pending(ctx, LiveReceiver.EXTEND, b.id))
        }
        if (b.status == "paused") n.setUsesChronometer(false).setShowWhen(false).clearActions()
            .addAction(0, "Resume", LiveReceiver.pending(ctx, LiveReceiver.RESUME, b.id))
            .addAction(0, "Done", LiveReceiver.pending(ctx, LiveReceiver.DONE, b.id))
        val settings = app.tempus.data.Settings(ctx)
        val built = when {
            settings.runningStyle == "media" -> NowPlaying.notification(ctx, n, b, task, start, end, now)
            Build.VERSION.SDK_INT >= 36 && b.status != "paused" -> liveUpdate(ctx, b, task, start, end, total, done, text, open)
            else -> n.build()
        }
        try { nm.notify(ID, built) } catch (_: SecurityException) { /* permission revoked meanwhile */ }
    }

    /** Android 16 Live Update: segments = subtasks in the area colour, points = subtask boundaries. */
    @androidx.annotation.RequiresApi(36)
    private fun liveUpdate(
        ctx: Context, b: RBlock, task: app.tempus.data.RTask?, start: Long, end: Long, total: Int, done: Int,
        text: String, open: PendingIntent,
    ): android.app.Notification {
        val c = Areas.color(task?.area ?: b.area)
        val argb = android.graphics.Color.argb(255, (c.red * 255).toInt(), (c.green * 255).toInt(), (c.blue * 255).toInt())
        val faded = android.graphics.Color.argb(110, (c.red * 255).toInt(), (c.green * 255).toInt(), (c.blue * 255).toInt())
        val steps = task?.checklist.orEmpty()
        val style = android.app.Notification.ProgressStyle().setStyledByProgress(true).setProgress(done)
        if (steps.size >= 2) {
            val each = total / steps.size
            steps.forEachIndexed { i, st ->
                val len = if (i == steps.lastIndex) total - each * (steps.size - 1) else each
                style.addProgressSegment(android.app.Notification.ProgressStyle.Segment(len.coerceAtLeast(1)).setColor(if (st.done) argb else faded))
                if (i < steps.lastIndex) style.addProgressPoint(android.app.Notification.ProgressStyle.Point(each * (i + 1)).setColor(argb))
            }
        } else style.addProgressSegment(android.app.Notification.ProgressStyle.Segment(total).setColor(argb))
        val bld = android.app.Notification.Builder(ctx, CHANNEL)
            .setSmallIcon(R.drawable.ic_stat_tempus)
            .setContentTitle(b.title).setContentText(text)
            .setOngoing(true).setOnlyAlertOnce(true)
            .setCategory(android.app.Notification.CATEGORY_PROGRESS)
            .setVisibility(android.app.Notification.VISIBILITY_PUBLIC)
            .setWhen(end).setShowWhen(true).setUsesChronometer(true).setChronometerCountDown(true) // the chip counts down
            .setStyle(style).setContentIntent(open)
            .addExtras(android.os.Bundle().apply { putBoolean("android.requestPromotedOngoing", true) })
        fun act(label: String, action: String) =
            android.app.Notification.Action.Builder(null as android.graphics.drawable.Icon?, label, LiveReceiver.pending(ctx, action, b.id)).build()
        if (b.task_id != null) {
            if (b.status == "planned") bld.addAction(act("Start", LiveReceiver.START))
            bld.addAction(act("Done", LiveReceiver.DONE))
            if (b.status == "active") bld.addAction(act("Pause", LiveReceiver.PAUSE))
            bld.addAction(act("+10 min", LiveReceiver.EXTEND))
        }
        return bld.build()
    }

    /** Whether Android 16 will show it as a Live Update (the user can turn this off per app). */
    fun liveUpdatesOn(ctx: Context): Boolean = Build.VERSION.SDK_INT >= 36 &&
        ctx.getSystemService(NotificationManager::class.java).canPostPromotedNotifications()

    /** Wake at the next block boundary (start of the next block, or end of this one) to re-draw. */
    private fun scheduleNext(ctx: Context, snap: Snapshot, now: Long) {
        val next = (snap.blocks.filter { it.kind != "routine" && it.status in setOf("planned", "active") }
            .flatMap { listOf(ms(it.start_at), ms(it.end_at)) } + listOf(now + 15 * 60_000L)).filter { it > now + 1000 }.minOrNull() ?: return
        val am = ctx.getSystemService(AlarmManager::class.java)
        am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, next, LiveReceiver.pending(ctx, LiveReceiver.REFRESH, 0))
    }
}
