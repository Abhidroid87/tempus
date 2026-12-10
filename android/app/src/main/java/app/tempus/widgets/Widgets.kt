package app.tempus.widgets

import android.content.Context
import android.content.Intent
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.glance.GlanceId
import androidx.glance.GlanceModifier
import androidx.glance.action.clickable
import androidx.glance.appwidget.GlanceAppWidget
import androidx.glance.appwidget.GlanceAppWidgetReceiver
import androidx.glance.appwidget.action.actionSendBroadcast
import androidx.glance.appwidget.action.actionStartActivity
import androidx.glance.appwidget.cornerRadius
import androidx.glance.appwidget.provideContent
import androidx.glance.appwidget.updateAll
import androidx.glance.background
import androidx.glance.color.ColorProvider
import androidx.glance.layout.*
import androidx.glance.text.FontWeight
import androidx.glance.text.Text
import androidx.glance.text.TextStyle
import app.tempus.data.Repository
import app.tempus.data.Snapshot
import app.tempus.data.ms
import app.tempus.live.LiveBlock
import app.tempus.live.LiveReceiver
import app.tempus.ui.MainActivity
import kotlinx.coroutines.flow.first
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter

/**
 * Home-screen widgets (Jetpack Glance). They re-render after every sync, every action and at block
 * boundaries (LiveReceiver alarms). Times read "until 10:10" instead of ticking: widgets can't redraw
 * every second without costing battery.
 */
object Widgets {
    suspend fun updateAll(ctx: Context) {
        runCatching { NowWidget().updateAll(ctx) }
        runCatching { TodayWidget().updateAll(ctx) }
        runCatching { RewardWidget().updateAll(ctx) }
    }
}

private val HM = DateTimeFormatter.ofPattern("HH:mm").withZone(ZoneId.systemDefault())
private fun hm(iso: String) = HM.format(Instant.ofEpochMilli(ms(iso)))
// Same look as the app: black tiles, status colours (green running, cyan next, amber paused, red missed).
private fun fixed(c: Long) = ColorProvider(day = Color(c), night = Color(c))
private val card = fixed(0xFF0E0E10)
private val ink = fixed(0xFFEDEDEE)
private val muted = fixed(0xFF8B8B92)
private val wash = fixed(0xFF19191C)
private val black = fixed(0xFF000000)
private fun status(b: app.tempus.data.RBlock) = ColorProvider(day = app.tempus.ui.Status.of(b), night = app.tempus.ui.Status.of(b))
private val planned = ColorProvider(day = app.tempus.ui.Status.Planned, night = app.tempus.ui.Status.Planned)
private fun openApp(ctx: Context, taskId: Long? = null, quickAdd: Boolean = false) = actionStartActivity(
    Intent(ctx, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
        .apply { taskId?.let { putExtra(MainActivity.EXTRA_TASK, it) }; if (quickAdd) putExtra(MainActivity.EXTRA_QUICK_ADD, true) },
)

@Composable
private fun Label(text: String, color: androidx.glance.unit.ColorProvider = muted) = Text(text.uppercase(), style = TextStyle(color = color, fontSize = 10.sp, fontWeight = FontWeight.Bold))

// (a) Now: the block you're in, minutes left, the next subtask, and Done.
class NowWidget : GlanceAppWidget() {
    override suspend fun provideGlance(context: Context, id: GlanceId) {
        val snap = Repository.get(context).snapshot.first()
        provideContent { NowContent(context, snap) }
    }
}

@Composable
private fun NowContent(ctx: Context, snap: Snapshot) {
    val now = System.currentTimeMillis()
    val b = LiveBlock.current(snap) ?: snap.paused(now)
    val next = snap.upcoming(now).firstOrNull()
    Column(GlanceModifier.fillMaxSize().background(card).cornerRadius(20.dp).padding(14.dp).clickable(openApp(ctx, b?.task_id ?: next?.task_id))) {
        if (b != null) {
            val task = b.task_id?.let { snap.tasks[it] }
            val c = status(b)
            Label(app.tempus.ui.Status.label(b), c)
            Spacer(GlanceModifier.height(4.dp))
            Text(b.title, maxLines = 2, style = TextStyle(color = ink, fontSize = 15.sp, fontWeight = FontWeight.Bold))
            Text(if (b.status == "paused") "paused" else "until ${hm(b.end_at)} · ${((ms(b.end_at) - now) / 60000).coerceAtLeast(0)} min left",
                style = TextStyle(color = muted, fontSize = 12.sp))
            task?.checklist?.firstOrNull { !it.done }?.let { Text("Next: ${it.title}", maxLines = 1, style = TextStyle(color = ink, fontSize = 12.sp)) }
            Spacer(GlanceModifier.defaultWeight())
            if (b.task_id != null || b.kind == "goal") Row(GlanceModifier.fillMaxWidth()) {
                val second = when (b.status) { "active" -> "Pause" to LiveReceiver.PAUSE; "paused" -> "Resume" to LiveReceiver.RESUME; else -> "Start" to LiveReceiver.START }
                Box(GlanceModifier.defaultWeight().background(wash).cornerRadius(99.dp).padding(vertical = 7.dp)
                    .clickable(actionSendBroadcast(LiveReceiver.intent(ctx, second.second, b.id))), contentAlignment = Alignment.Center) {
                    Text(second.first, style = TextStyle(color = ink, fontWeight = FontWeight.Medium))
                }
                Spacer(GlanceModifier.width(8.dp))
                Box(GlanceModifier.defaultWeight().background(c).cornerRadius(99.dp).padding(vertical = 7.dp)
                    .clickable(actionSendBroadcast(LiveReceiver.intent(ctx, LiveReceiver.DONE, b.id))), contentAlignment = Alignment.Center) {
                    Text("Done", style = TextStyle(color = black, fontWeight = FontWeight.Bold))
                }
            }
        } else {
            Label("Next up", planned)
            Spacer(GlanceModifier.height(4.dp))
            Text(next?.title ?: "Nothing planned", maxLines = 2, style = TextStyle(color = ink, fontSize = 15.sp, fontWeight = FontWeight.Bold))
            next?.let { Text("at ${hm(it.start_at)}", style = TextStyle(color = planned, fontSize = 12.sp)) }
        }
    }
}

// (b) Today: a colour-coded strip of the day's blocks (breaks are the gaps) and the next three.
class TodayWidget : GlanceAppWidget() {
    override suspend fun provideGlance(context: Context, id: GlanceId) {
        val snap = Repository.get(context).snapshot.first()
        provideContent { TodayContent(context, snap) }
    }
}

@Composable
private fun TodayContent(ctx: Context, snap: Snapshot) {
    val now = System.currentTimeMillis()
    val day = java.time.LocalDate.now()
    val blocks = snap.blocks.filter { it.kind != "routine" && it.status != "superseded" &&
        Instant.ofEpochMilli(ms(it.start_at)).atZone(ZoneId.systemDefault()).toLocalDate() == day }
    Column(GlanceModifier.fillMaxSize().background(card).cornerRadius(20.dp).padding(14.dp).clickable(openApp(ctx))) {
        Label("Today · ${blocks.count { it.status == "done" }}/${blocks.size} done")
        Spacer(GlanceModifier.height(6.dp))
        if (blocks.isEmpty()) Text("Nothing planned today", style = TextStyle(color = muted, fontSize = 13.sp))
        else {
            val lo = ms(blocks.first().start_at)
            val span = (ms(blocks.maxOf { it.end_at }) - lo).coerceAtLeast(1)
            val width = 280 // dp the strip is drawn into; Glance rows can't size by fraction
            Row(GlanceModifier.fillMaxWidth().height(22.dp).background(wash).cornerRadius(6.dp)) {
                var cursor = lo
                blocks.forEach { b ->
                    val gap = ((ms(b.start_at) - cursor) * width / span).toInt().coerceAtLeast(0)
                    if (gap > 0) Spacer(GlanceModifier.width(gap.dp))
                    val w = ((ms(b.end_at) - ms(b.start_at)) * width / span).toInt().coerceAtLeast(3)
                    Box(GlanceModifier.width(w.dp).fillMaxHeight().background(status(b)).cornerRadius(5.dp)) {}  // coloured by status
                    cursor = ms(b.end_at)
                }
            }
            Spacer(GlanceModifier.height(8.dp))
            blocks.filter { ms(it.end_at) > now }.take(3).forEach { b ->
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Box(GlanceModifier.size(8.dp).background(status(b)).cornerRadius(4.dp)) {}
                    Spacer(GlanceModifier.width(6.dp))
                    Text("${hm(b.start_at)}  ${b.title}", maxLines = 1, style = TextStyle(color = ink, fontSize = 12.sp))
                }
            }
        }
    }
}

// (c) Rewards + quick capture: the balance, how the day is going, and a one-tap add.
class RewardWidget : GlanceAppWidget() {
    override suspend fun provideGlance(context: Context, id: GlanceId) {
        val snap = Repository.get(context).snapshot.first()
        provideContent { RewardContent(context, snap) }
    }
}

@Composable
private fun RewardContent(ctx: Context, snap: Snapshot) {
    Column(GlanceModifier.fillMaxSize().background(card).cornerRadius(20.dp).padding(14.dp)) {
        Label("Earned", ColorProvider(day = app.tempus.ui.Status.Paused, night = app.tempus.ui.Status.Paused))
        Text("${snap.balance} min", style = TextStyle(color = ink, fontSize = 24.sp, fontWeight = FontWeight.Bold))
        snap.day?.recap?.let { r -> Text("${r.blocks_done} of ${r.blocks_planned} blocks done as planned", style = TextStyle(color = muted, fontSize = 12.sp)) }
        Spacer(GlanceModifier.defaultWeight())
        Box(GlanceModifier.fillMaxWidth().background(wash).cornerRadius(99.dp).padding(horizontal = 12.dp, vertical = 8.dp)
            .clickable(openApp(ctx, quickAdd = true))) {
            Text("＋ Quick add…", style = TextStyle(color = muted, fontSize = 13.sp))
        }
    }
}

class NowWidgetReceiver : GlanceAppWidgetReceiver() { override val glanceAppWidget: GlanceAppWidget = NowWidget() }
class TodayWidgetReceiver : GlanceAppWidgetReceiver() { override val glanceAppWidget: GlanceAppWidget = TodayWidget() }
class RewardWidgetReceiver : GlanceAppWidgetReceiver() { override val glanceAppWidget: GlanceAppWidget = RewardWidget() }
