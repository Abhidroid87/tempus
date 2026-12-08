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
 * This is the Android 13-15 form and also what Android 16 shows today. The Android 16 Live Update
 * (status-bar chip, coloured segments per subtask, milestone points via Notification.ProgressStyle)
 * needs compileSdk/targetSdk 36 and is added once that SDK is installed (see android/README.md).
 * Alarms at block boundaries re-draw it, so it appears and disappears even when the app is closed.
 */
object LiveBlock {
    private const val CHANNEL = "live_block"
    private const val ID = 4201

    fun ensureChannel(ctx: Context) {
        val nm = ctx.getSystemService(NotificationManager::class.java)
        if (nm.getNotificationChannel(CHANNEL) == null) {
            nm.createNotificationChannel(NotificationChannel(CHANNEL, "Current focus block", NotificationManager.IMPORTANCE_LOW).apply {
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
        val b = current(snap, now)
        if (b == null || !allowed(ctx)) { nm.cancel(ID); return }
        ensureChannel(ctx)
        val task = b.task_id?.let { snap.tasks[it] }
        val start = snap.startedAt[b.id] ?: ms(b.start_at)
        val end = ms(b.end_at)
        val total = ((end - start) / 60000).toInt().coerceAtLeast(1)
        val done = ((now - start) / 60000).toInt().coerceIn(0, total)
        val nextStep = task?.checklist?.firstOrNull { !it.done }?.title
        val steps = task?.checklist.orEmpty()
        val text = buildString {
            append(if (b.status == "active") "In progress" else "Starts now")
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
        try { nm.notify(ID, n.build()) } catch (_: SecurityException) { /* permission revoked meanwhile */ }
    }

    /** Wake at the next block boundary (start of the next block, or end of this one) to re-draw. */
    private fun scheduleNext(ctx: Context, snap: Snapshot, now: Long) {
        val next = (snap.blocks.filter { it.kind != "routine" && it.status in setOf("planned", "active") }
            .flatMap { listOf(ms(it.start_at), ms(it.end_at)) } + listOf(now + 15 * 60_000L)).filter { it > now + 1000 }.minOrNull() ?: return
        val am = ctx.getSystemService(AlarmManager::class.java)
        am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, next, LiveReceiver.pending(ctx, LiveReceiver.REFRESH, 0))
    }
}
