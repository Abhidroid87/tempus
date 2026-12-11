package app.tempus.live

import android.Manifest
import android.app.AlarmManager
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Paint
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import app.tempus.R
import app.tempus.data.RBlock
import app.tempus.data.Settings
import app.tempus.data.Snapshot
import app.tempus.data.ms
import app.tempus.ui.Areas
import app.tempus.ui.MainActivity
import org.json.JSONArray
import org.json.JSONObject
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter

/**
 * The one Tempus notification. It stays at the top of the shade (ongoing) and everything lands in it:
 * the block you're in (countdown, progress, Done / Pause / +10), reminders, "5 min left", time's up, free time
 * the PC planned, the morning plan and evening review. The newest alert is the headline (with its buttons);
 * today's earlier alerts are listed under it, each with an icon. Sounds are played by [Sound], once.
 *
 * Android 16: while a block runs (and nothing new happened) it's a Live Update with a status-bar countdown
 * chip and one progress segment per step. The full-screen block-start alarm reuses the same notification
 * id on the silent "Alarm" channel, so there is still only one Tempus notification.
 */
object Hub {
    const val ID = 4201
    const val CHANNEL = "tempus_hub"
    const val ALARM_CHANNEL = "tempus_alarm"
    private val LEGACY = listOf("reminders", "free_time", "live_block", "block_reminders", "block_transitions", "alarms",
        "daily_rituals", "suggestions", "up_next", "active_block")
    private val HM = DateTimeFormatter.ofPattern("h:mm a").withZone(ZoneId.systemDefault())
    private const val FLAGS = PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT

    /** An alert shown as the headline until it expires (kept in prefs so it survives the process). */
    data class Event(
        val kind: String, val icon: String, val title: String, val text: String, val expires: Long,
        val blockId: Long = 0, val gapId: String = "", val color: Int = 0xFFEDEDED.toInt(), val at: Long = System.currentTimeMillis(),
    ) {
        fun json() = JSONObject().put("kind", kind).put("icon", icon).put("title", title).put("text", text).put("expires", expires)
            .put("blockId", blockId).put("gapId", gapId).put("color", color).put("at", at)
        companion object {
            fun of(o: JSONObject) = Event(o.getString("kind"), o.getString("icon"), o.getString("title"), o.optString("text"),
                o.getLong("expires"), o.optLong("blockId"), o.optString("gapId"), o.optInt("color", 0xFFEDEDED.toInt()), o.optLong("at"))
        }
    }

    fun allowed(ctx: Context) = Build.VERSION.SDK_INT < 33 ||
        ContextCompat.checkSelfPermission(ctx, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED

    fun current(snap: Snapshot, now: Long = System.currentTimeMillis()): RBlock? = snap.current(now)?.takeIf { it.kind != "routine" }

    fun channels(ctx: Context) {
        val nm = ctx.getSystemService(NotificationManager::class.java)
        LEGACY.forEach { if (nm.getNotificationChannel(it) != null) nm.deleteNotificationChannel(it) }
        if (nm.getNotificationChannel(CHANNEL) == null) nm.createNotificationChannel(
            NotificationChannel(CHANNEL, "Tempus", NotificationManager.IMPORTANCE_DEFAULT).apply {
                description = "Everything Tempus tells you, in one place at the top"
                setSound(null, null); enableVibration(false); setShowBadge(false)  // Sound.kt plays what you picked
            })
        if (nm.getNotificationChannel(ALARM_CHANNEL) == null) nm.createNotificationChannel(
            NotificationChannel(ALARM_CHANNEL, "Block-start alarm", NotificationManager.IMPORTANCE_HIGH).apply {
                description = "Full screen when a block starts (the sound is the one you picked in Tempus)"
                setSound(null, null); enableVibration(false)
            })
    }

    // ------------------------------------------------------------------ alerts
    private fun prefs(ctx: Context) = ctx.getSharedPreferences("tempus_hub", Context.MODE_PRIVATE)

    fun event(ctx: Context): Event? = prefs(ctx).getString("event", null)?.let { runCatching { Event.of(JSONObject(it)) }.getOrNull() }

    /** Show an alert as the headline, add it to today's list, make a sound (unless quiet), re-draw. */
    fun alert(ctx: Context, snap: Snapshot, e: Event, sound: Boolean = true, strong: Boolean = false) {
        val p = prefs(ctx)
        val today = java.time.LocalDate.now().toString()
        val feed = (if (p.getString("feed_day", "") == today) JSONArray(p.getString("feed", "[]")) else JSONArray())
        feed.put(JSONObject().put("at", e.at).put("icon", e.icon).put("text", e.title))
        val keep = JSONArray().apply { for (i in maxOf(0, feed.length() - 8) until feed.length()) put(feed.get(i)) }
        p.edit().putString("event", e.json().toString()).putString("feed", keep.toString()).putString("feed_day", today).apply()
        if (sound && !(Settings(ctx).quietNow() && e.kind in setOf("free", "idea"))) Sound.chime(ctx, strong)
        refresh(ctx, snap)
    }

    fun clearEvent(ctx: Context, kind: String? = null) {
        val e = event(ctx) ?: return
        if (kind == null || e.kind == kind) prefs(ctx).edit().remove("event").apply()
    }

    private fun feed(ctx: Context): List<Triple<Long, String, String>> {
        val p = prefs(ctx)
        if (p.getString("feed_day", "") != java.time.LocalDate.now().toString()) return emptyList()
        val a = JSONArray(p.getString("feed", "[]"))
        return (0 until a.length()).map { a.getJSONObject(it) }.map { Triple(it.getLong("at"), it.getString("icon"), it.getString("text")) }
    }

    // ------------------------------------------------------------------ drawing
    fun refresh(ctx: Context, snap: Snapshot) {
        val now = System.currentTimeMillis()
        scheduleNext(ctx, snap, now)
        val nm = NotificationManagerCompat.from(ctx)
        if (!allowed(ctx)) return
        channels(ctx)
        val s = Settings(ctx)
        val ev = event(ctx)?.takeIf { it.expires > now }
        if (ev == null) clearEvent(ctx)
        val b = current(snap, now) ?: snap.paused(now)
        val next = snap.upcoming(now).firstOrNull()
        if (ev == null && b == null && !s.hubAlways) { nm.cancel(ID); return }

        val today = snap.blocks.filter { it.kind != "routine" && app.tempus.ui.sameDay(ms(it.start_at), now) }
        val doneToday = today.count { it.status == "done" }
        val task = b?.task_id?.let { snap.tasks[it] }
        val n = NotificationCompat.Builder(ctx, CHANNEL).setSmallIcon(R.drawable.ic_stat_tempus)
            .setOngoing(true).setOnlyAlertOnce(true).setSilent(true).setAutoCancel(false)
            .setVisibility(NotificationCompat.VISIBILITY_PUBLIC)
            .setSubText(if (today.isEmpty()) "Tempus" else "$doneToday of ${today.size} done today")
            .setContentIntent(open(ctx, b?.task_id ?: next?.task_id))

        val lines = mutableListOf<String>()
        when {
            ev != null -> {
                n.setContentTitle("${ev.icon}  ${ev.title}").setContentText(ev.text)
                    .setLargeIcon(badge(ev.icon, ev.color)).setCategory(NotificationCompat.CATEGORY_REMINDER)
                    .setWhen(ev.at).setShowWhen(true)
                if (ev.text.isNotBlank()) lines += ev.text
                actionsFor(ctx, snap, ev).forEach { (label, pi) -> n.addAction(0, label, pi) }
            }
            b != null -> {
                val start = snap.startedAt[b.id] ?: ms(b.start_at)
                val end = ms(b.end_at)
                val total = ((end - start) / 60000).toInt().coerceAtLeast(1)
                val done = ((now - start) / 60000).toInt().coerceIn(0, total)
                val steps = task?.checklist.orEmpty()
                val state = when (b.status) { "active" -> "In progress"; "paused" -> "Paused"; else -> "Starts now" }
                val nextStep = steps.firstOrNull { !it.done }?.title
                n.setContentTitle("▶  ${b.title}")
                    .setContentText(state + (nextStep?.let { " · next: $it" } ?: "") + if (steps.isNotEmpty()) " · ${steps.count { it.done }}/${steps.size} steps" else "")
                    .setLargeIcon(badge(if (b.status == "paused") "⏸" else "▶", argb(Areas.color(task?.area ?: b.area))))
                    .setCategory(NotificationCompat.CATEGORY_PROGRESS)
                if (b.status != "paused") n.setWhen(end).setShowWhen(true).setUsesChronometer(true).setChronometerCountDown(true)
                n.setProgress(total, done, false)
                nextStep?.let { lines += "Next step: $it" }
                blockActions(ctx, b).forEach { (label, pi) -> n.addAction(0, label, pi) }
                if (ev == null && Build.VERSION.SDK_INT >= 36 && b.status == "active") {
                    post(ctx, liveUpdate(ctx, snap, b, start, end, total, done, n)); return
                }
            }
            next != null -> {
                val mins = ((ms(next.start_at) - now) / 60000).toInt()
                n.setContentTitle("⏭  Next: ${next.title}")
                    .setContentText("${HM.format(Instant.ofEpochMilli(ms(next.start_at)))}" + if (mins in 0..120) " · in $mins min" else "")
                    .setLargeIcon(badge("⏭", app.tempus.ui.Brand.Violet.let { argb(it) }))
                    .setWhen(ms(next.start_at)).setShowWhen(true).setUsesChronometer(mins in 0..60).setChronometerCountDown(true)
                    .setCategory(NotificationCompat.CATEGORY_STATUS)
                if (today.isNotEmpty()) n.setProgress(today.size, doneToday, false)
                if (next.task_id != null || next.kind == "goal") n.addAction(0, "Start now", LiveReceiver.pending(ctx, LiveReceiver.START, next.id))
            }
            else -> n.setContentTitle("✨  Nothing scheduled right now")
                .setContentText(snap.freeTime.firstOrNull()?.let { "Free until ${HM.format(Instant.ofEpochMilli(ms(it.end_at)))}" } ?: "Tap to plan with Tempus")
                .setLargeIcon(badge("✨", app.tempus.ui.Brand.Violet.let { argb(it) })).setCategory(NotificationCompat.CATEGORY_STATUS)
        }
        // today's earlier alerts, newest first, each with its icon and time
        feed(ctx).reversed().drop(if (ev != null) 1 else 0).take(5).forEach { (at, icon, text) ->
            lines += "$icon  ${HM.format(Instant.ofEpochMilli(at))}  $text"
        }
        if (lines.isNotEmpty()) n.setStyle(NotificationCompat.InboxStyle().also { st -> lines.forEach { st.addLine(it) } })
        post(ctx, n.build())
    }

    private fun post(ctx: Context, n: android.app.Notification) {
        try { NotificationManagerCompat.from(ctx).notify(ID, n) } catch (_: SecurityException) { /* permission revoked meanwhile */ }
    }

    private fun open(ctx: Context, taskId: Long? = null, chat: String? = null, code: Int = 0) = PendingIntent.getActivity(
        ctx, 6000 + code, Intent(ctx, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
            .apply { taskId?.let { putExtra(MainActivity.EXTRA_TASK, it) }; chat?.let { putExtra(MainActivity.EXTRA_CHAT, it) } }, FLAGS,
    )

    private fun receiver(ctx: Context, action: String, code: Int, extras: Intent.() -> Unit = {}) = PendingIntent.getBroadcast(
        ctx, code, Intent(ctx, ReminderReceiver::class.java).setAction(action).apply(extras), FLAGS)

    private fun blockActions(ctx: Context, b: RBlock): List<Pair<String, PendingIntent>> = buildList {
        if (b.status == "paused") {
            add("Resume" to LiveReceiver.pending(ctx, LiveReceiver.RESUME, b.id)); add("Done" to LiveReceiver.pending(ctx, LiveReceiver.DONE, b.id))
            return@buildList
        }
        if (b.task_id == null && b.kind != "goal") return@buildList
        if (b.status == "planned") add("Start" to LiveReceiver.pending(ctx, LiveReceiver.START, b.id))
        add("Done" to LiveReceiver.pending(ctx, LiveReceiver.DONE, b.id))
        if (b.status == "active") add("Pause" to LiveReceiver.pending(ctx, LiveReceiver.PAUSE, b.id))
        if (size < 3) add("+10 min" to LiveReceiver.pending(ctx, LiveReceiver.EXTEND, b.id))
    }

    private fun actionsFor(ctx: Context, snap: Snapshot, e: Event): List<Pair<String, PendingIntent>> {
        val dismiss = "Dismiss" to receiver(ctx, Reminders.DISMISS, 7600)
        val b = snap.blocks.firstOrNull { it.id == e.blockId }
        return when (e.kind) {
            "remind" -> buildList {
                if (b != null && (b.task_id != null || b.kind == "goal")) add("Start now" to LiveReceiver.pending(ctx, LiveReceiver.START, b.id))
                add("Snooze 5 min" to receiver(ctx, Reminders.KIND_SNOOZE, 7300 + (e.blockId % 1000).toInt()) { putExtra("block_id", e.blockId) })
                // "Not ready": say why (opens the alarm screen on its reasons, silently)
                add("Not ready" to PendingIntent.getActivity(ctx, 7800 + (e.blockId % 1000).toInt(),
                    TaskAlarmActivity.intent(ctx, e.blockId, b?.title ?: "", askWhy = true), FLAGS))
            }
            "ending" -> listOf("Done" to LiveReceiver.pending(ctx, LiveReceiver.DONE, e.blockId),
                "+10 min" to LiveReceiver.pending(ctx, LiveReceiver.EXTEND, e.blockId), dismiss)
            "end" -> listOf("Done" to LiveReceiver.pending(ctx, LiveReceiver.DONE, e.blockId),
                "+10 min" to LiveReceiver.pending(ctx, LiveReceiver.EXTEND, e.blockId), dismiss)
            "morning" -> listOf("I'm in" to receiver(ctx, Reminders.KIND_ACCEPT, 7401),
                "Adjust" to open(ctx, chat = "Let's adjust today's plan: ", code = 11), dismiss)
            "evening" -> buildList {
                if (snap.day?.repeat_offer?.isNotEmpty() == true) add("Same tomorrow" to receiver(ctx, Reminders.KIND_REPEAT, 7402))
                add("Review" to open(ctx, code = 12)); add(dismiss)
            }
            "free" -> buildList {
                snap.freeTime.firstOrNull { it.id == e.gapId }?.suggestions?.take(2)?.forEachIndexed { i, sg ->
                    add(sg.title.take(22) to receiver(ctx, Reminders.FREE_USE, 7110 + i) { putExtra("gap", e.gapId); putExtra("index", i) })
                }
                add("Keep it free" to receiver(ctx, Reminders.DISMISS, 7601))
            }
            "idea" -> buildList {
                snap.nudge?.suggestions?.take(2)?.forEachIndexed { i, sg ->
                    add(sg.title.take(22) to receiver(ctx, Reminders.USE_IDEA, 7100 + i) { putExtra("nudge_id", snap.nudge.id); putExtra("index", i) })
                }
                if (snap.nudge?.kind == "checkin") add("Tell Tempus" to open(ctx, chat = "Right now I'm ", code = 15)) else add(dismiss)
            }
            "why" -> buildList {
                app.tempus.data.WHY_REASONS.take(2).forEachIndexed { i, (k, l) ->
                    add(l to receiver(ctx, Reminders.WHY, 7650 + i) { putExtra("block_id", e.blockId); putExtra("reason", k) })
                }
                add("Reply" to open(ctx, snap.nudge?.task_id, code = 16))
            }
            else -> listOf(dismiss)
        }.take(3)
    }

    /** Android 16 Live Update: segments = steps in the area colour, points = step boundaries. */
    private fun liveUpdate(ctx: Context, snap: Snapshot, b: RBlock, start: Long, end: Long, total: Int, done: Int,
                           compat: NotificationCompat.Builder): android.app.Notification {
        if (Build.VERSION.SDK_INT < 36) return compat.build()
        val task = b.task_id?.let { snap.tasks[it] }
        val c = Areas.color(task?.area ?: b.area)
        val solid = argb(c)
        val faded = android.graphics.Color.argb(110, (c.red * 255).toInt(), (c.green * 255).toInt(), (c.blue * 255).toInt())
        val steps = task?.checklist.orEmpty()
        val style = android.app.Notification.ProgressStyle().setStyledByProgress(true).setProgress(done)
        if (steps.size >= 2) {
            val each = total / steps.size
            steps.forEachIndexed { i, st ->
                val len = if (i == steps.lastIndex) total - each * (steps.size - 1) else each
                style.addProgressSegment(android.app.Notification.ProgressStyle.Segment(len.coerceAtLeast(1)).setColor(if (st.done) solid else faded))
                if (i < steps.lastIndex) style.addProgressPoint(android.app.Notification.ProgressStyle.Point(each * (i + 1)).setColor(solid))
            }
        } else style.addProgressSegment(android.app.Notification.ProgressStyle.Segment(total).setColor(solid))
        val built = compat.build()
        val bld = android.app.Notification.Builder(ctx, CHANNEL)
            .setSmallIcon(R.drawable.ic_stat_tempus)
            .setContentTitle(built.extras.getCharSequence(android.app.Notification.EXTRA_TITLE))
            .setContentText(built.extras.getCharSequence(android.app.Notification.EXTRA_TEXT))
            .setOngoing(true).setOnlyAlertOnce(true)
            .setCategory(android.app.Notification.CATEGORY_PROGRESS)
            .setVisibility(android.app.Notification.VISIBILITY_PUBLIC)
            .setWhen(end).setShowWhen(true).setUsesChronometer(true).setChronometerCountDown(true)
            .setStyle(style).setContentIntent(built.contentIntent)
            .addExtras(android.os.Bundle().apply { putBoolean("android.requestPromotedOngoing", true) })
        blockActions(ctx, b).forEach { (label, pi) ->
            bld.addAction(android.app.Notification.Action.Builder(null as android.graphics.drawable.Icon?, label, pi).build())
        }
        return bld.build()
    }

    /** A round badge in the alert's colour with its symbol: the notification's large icon. */
    private fun badge(symbol: String, color: Int): Bitmap {
        val size = 128
        val bmp = Bitmap.createBitmap(size, size, Bitmap.Config.ARGB_8888)
        val cv = Canvas(bmp)
        val p = Paint(Paint.ANTI_ALIAS_FLAG)
        p.color = android.graphics.Color.argb(255, 18, 18, 20); cv.drawCircle(size / 2f, size / 2f, size / 2f, p)
        p.color = color; p.alpha = 70; cv.drawCircle(size / 2f, size / 2f, size / 2f - 4, p)
        p.style = Paint.Style.STROKE; p.strokeWidth = 5f; p.alpha = 255; cv.drawCircle(size / 2f, size / 2f, size / 2f - 4, p)
        p.style = Paint.Style.FILL; p.textSize = 58f; p.textAlign = Paint.Align.CENTER; p.color = android.graphics.Color.WHITE
        val y = size / 2f - (p.descent() + p.ascent()) / 2
        cv.drawText(symbol, size / 2f, y, p)
        return bmp
    }

    fun argb(c: androidx.compose.ui.graphics.Color) =
        android.graphics.Color.argb(255, (c.red * 255).toInt(), (c.green * 255).toInt(), (c.blue * 255).toInt())

    /** Wake at the next block boundary (start of the next block, end of this one) or when the alert expires. */
    private fun scheduleNext(ctx: Context, snap: Snapshot, now: Long) {
        val next = (snap.blocks.filter { it.kind != "routine" && it.status in setOf("planned", "active") }
            .flatMap { listOf(ms(it.start_at), ms(it.end_at)) } + listOfNotNull(event(ctx)?.expires) + listOf(now + 15 * 60_000L))
            .filter { it > now + 1000 }.minOrNull() ?: return
        ctx.getSystemService(AlarmManager::class.java)
            .setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, next, LiveReceiver.pending(ctx, LiveReceiver.REFRESH, 0))
    }
}
