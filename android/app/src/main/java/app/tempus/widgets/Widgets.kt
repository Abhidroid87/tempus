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
import app.tempus.ui.Areas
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
private val card = ColorProvider(day = Color(0xFFFFFFFF), night = Color(0xFF1E2128))
private val ink = ColorProvider(day = Color(0xFF16202E), night = Color(0xFFE5EBF3))
private val muted = ColorProvider(day = Color(0xFF5B6878), night = Color(0xFF9AA7B8))
private val wash = ColorProvider(day = Color(0xFFEEF3FA), night = Color(0xFF2A2F38))
private fun area(a: String?) = ColorProvider(day = Areas.color(a, false), night = Areas.color(a, true))
private fun openApp(ctx: Context, taskId: Long? = null, quickAdd: Boolean = false) = actionStartActivity(
    Intent(ctx, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
        .apply { taskId?.let { putExtra(MainActivity.EXTRA_TASK, it) }; if (quickAdd) putExtra(MainActivity.EXTRA_QUICK_ADD, true) },
)

@Composable
private fun Label(text: String) = Text(text.uppercase(), style = TextStyle(color = muted, fontSize = 10.sp, fontWeight = FontWeight.Medium))

// (a) Now: the block you're in, minutes left, the next subtask, and Done.
class NowWidget : GlanceAppWidget() {
    override suspend fun provideGlance(context: Context, id: GlanceId) {
        val snap = Repository.get(context).snapshot.first()
        provideContent { NowContent(context, snap) }
    }
}

@Composable
private fun NowContent(ctx: Context, snap: Snapshot) {
    val b = LiveBlock.current(snap)
    val next = snap.upcoming(System.currentTimeMillis()).firstOrNull()
    Column(GlanceModifier.fillMaxSize().background(card).cornerRadius(24.dp).padding(14.dp).clickable(openApp(ctx, b?.task_id))) {
        Label(if (b != null) "Now" else "Next")
        if (b != null) {
            val task = b.task_id?.let { snap.tasks[it] }
            Row(verticalAlignment = Alignment.CenterVertically) {
                Box(GlanceModifier.size(10.dp).background(area(task?.area ?: b.area)).cornerRadius(5.dp)) {}
                Spacer(GlanceModifier.width(6.dp))
                Text(b.title, maxLines = 2, style = TextStyle(color = ink, fontSize = 15.sp, fontWeight = FontWeight.Bold))
            }
            Text("until ${hm(b.end_at)} · ${((ms(b.end_at) - System.currentTimeMillis()) / 60000).coerceAtLeast(0)} min left",
                style = TextStyle(color = muted, fontSize = 12.sp))
            task?.checklist?.firstOrNull { !it.done }?.let { Text("Next: ${it.title}", maxLines = 1, style = TextStyle(color = ink, fontSize = 12.sp)) }
            Spacer(GlanceModifier.defaultWeight())
            if (b.task_id != null) Box(
                GlanceModifier.fillMaxWidth().background(area(task?.area ?: b.area)).cornerRadius(99.dp).padding(vertical = 7.dp)
                    .clickable(actionSendBroadcast(LiveReceiver.intent(ctx, LiveReceiver.DONE, b.id))),
                contentAlignment = Alignment.Center,
            ) { Text("Done", style = TextStyle(color = ColorProvider(Color.White, Color.White), fontWeight = FontWeight.Medium)) }
        } else {
            Text(next?.title ?: "Nothing planned", maxLines = 2, style = TextStyle(color = ink, fontSize = 15.sp, fontWeight = FontWeight.Bold))
            next?.let { Text("at ${hm(it.start_at)}", style = TextStyle(color = muted, fontSize = 12.sp)) }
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
    Column(GlanceModifier.fillMaxSize().background(card).cornerRadius(24.dp).padding(14.dp).clickable(openApp(ctx))) {
        Label("Today")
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
                    Box(GlanceModifier.width(w.dp).fillMaxHeight().background(area(b.area)).cornerRadius(5.dp)) {}
                    cursor = ms(b.end_at)
                }
            }
            Spacer(GlanceModifier.height(8.dp))
            blocks.filter { ms(it.end_at) > now }.take(3).forEach { b ->
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Box(GlanceModifier.size(8.dp).background(area(b.area)).cornerRadius(4.dp)) {}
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
    Column(GlanceModifier.fillMaxSize().background(card).cornerRadius(24.dp).padding(14.dp)) {
        Label("Earned")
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
