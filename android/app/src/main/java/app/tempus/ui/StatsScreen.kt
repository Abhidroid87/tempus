package app.tempus.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import app.tempus.data.Snapshot
import app.tempus.data.Usage
import java.time.LocalDate

private fun hm(m: Int) = if (m >= 60) "${m / 60}h ${"%02d".format(m % 60)}m" else "${m}m"

/** Stats (owner's "Status" reference): today's tiles, the 7-day focus journey, where time went by
 *  life area, Tempus's read of how it's going, and phone screen time. Numbers come from the PC's sync. */
@Composable
fun StatsScreen(snap: Snapshot) {
    val st = snap.stats
    val n = st?.stats
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).statusBarsPadding().padding(horizontal = 20.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp)) {
        Text("Status", Modifier.fillMaxWidth().padding(top = 12.dp), fontSize = 20.sp, fontWeight = FontWeight.SemiBold)
        Text("Today", fontWeight = FontWeight.SemiBold, fontSize = 18.sp)
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            Tile("Focus", n?.let { hm(it.focus_today_min) } ?: "–", Modifier.weight(1f))
            Tile("Blocks done", n?.let { "${it.blocks_done}/${it.blocks_planned}" } ?: "–", Modifier.weight(1f))
        }
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            Tile("Streak", n?.let { "${it.streak_days} days" } ?: "–", Modifier.weight(1f))
            Tile("Earned", n?.let { "${it.earned_today_min} min" } ?: "–", Modifier.weight(1f))
        }
        Text("Your focus journey", fontWeight = FontWeight.SemiBold, fontSize = 18.sp)
        SoftCard(Modifier.fillMaxWidth()) {
            Column(Modifier.padding(18.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text("Focus per day", fontWeight = FontWeight.SemiBold)
                        Text(n?.let { "${hm(it.week_focus_min)} this week · ${hm(it.last_week_focus_min)} last week" } ?: "Syncing…",
                            fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    Box(Modifier.clip(RoundedCornerShape(50)).background(Brand.VioletSoft).padding(horizontal = 12.dp, vertical = 6.dp)) {
                        Text("Last 7 days", color = Brand.Violet, fontSize = 12.sp, fontWeight = FontWeight.Medium)
                    }
                }
                Bars(st?.days.orEmpty())
            }
        }
        if (!st?.areas.isNullOrEmpty()) {
            Text("Where your week went", fontWeight = FontWeight.SemiBold, fontSize = 18.sp)
            SoftCard(Modifier.fillMaxWidth()) {
                val total = st!!.areas.values.sum().coerceAtLeast(1)
                Column(Modifier.padding(18.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    st.areas.forEach { (a, m) ->
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Text(Areas.labels[a] ?: a, Modifier.width(80.dp), fontSize = 13.sp)
                            Box(Modifier.weight(1f).height(10.dp).clip(RoundedCornerShape(5.dp)).background(MaterialTheme.colorScheme.surfaceVariant)) {
                                Box(Modifier.fillMaxHeight().fillMaxWidth(m.toFloat() / total).clip(RoundedCornerShape(5.dp)).background(areaColor(a)))
                            }
                            Text(hm(m), Modifier.width(64.dp).padding(start = 8.dp), fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                    }
                }
            }
        }
        if (st != null && st.points.isNotEmpty()) {
            Text("What Tempus sees", fontWeight = FontWeight.SemiBold, fontSize = 18.sp)
            SoftCard(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(18.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Text(st.headline, fontWeight = FontWeight.Medium)
                    st.points.forEach { p -> Row { Text("✦ ", color = Brand.Violet); Text(p.text, fontSize = 14.sp) } }
                }
            }
        }
        val ctx = LocalContext.current
        val usage = remember { Usage.today(ctx) }
        if (usage.isNotEmpty()) {
            Text("Phone today", fontWeight = FontWeight.SemiBold, fontSize = 18.sp)
            SoftCard(Modifier.fillMaxWidth()) {
                val max = usage.maxOf { it.second }.coerceAtLeast(1)
                Column(Modifier.padding(18.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    usage.take(6).forEach { (name, m) ->
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Text(name, Modifier.weight(1f), fontSize = 13.sp)
                            Text("$m min", fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                        LinearProgressIndicator(progress = { m.toFloat() / max }, Modifier.fillMaxWidth().height(6.dp).clip(RoundedCornerShape(3.dp)),
                            color = Color(0xFFF08A24), trackColor = Color(0xFFF08A24).copy(alpha = 0.12f))
                    }
                }
            }
        }
        Spacer(Modifier.height(110.dp))
    }
}

@Composable
private fun Tile(label: String, value: String, modifier: Modifier) {
    SoftCard(modifier, radius = 22.dp) {
        Column(Modifier.padding(16.dp)) {
            Text(label, fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Text(value, fontSize = 26.sp, fontWeight = FontWeight.Bold)
        }
    }
}

@Composable
private fun Bars(days: List<app.tempus.data.DayFocus>) {
    val top = (days.maxOfOrNull { maxOf(it.planned_min, it.done_min) } ?: 60).coerceAtLeast(60)
    val today = LocalDate.now().toString()
    Row(Modifier.fillMaxWidth().height(170.dp), horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.Bottom) {
        days.forEach { d ->
            val isToday = d.date == today
            Column(Modifier.weight(1f).fillMaxHeight(), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.Bottom) {
                Box(Modifier.fillMaxWidth().weight(1f), contentAlignment = Alignment.BottomCenter) {
                    Box(Modifier.fillMaxWidth().fillMaxHeight(d.planned_min.toFloat() / top).clip(RoundedCornerShape(12.dp)).background(Brand.VioletSoft))
                    Box(Modifier.fillMaxWidth().fillMaxHeight(d.done_min.toFloat() / top).clip(RoundedCornerShape(12.dp))
                        .background(Brush.verticalGradient(if (isToday) listOf(Color(0xFF9A82FF), Brand.Violet) else listOf(Color(0xFFCFC2FF), Color(0xFFA996FF)))))
                }
                Text(LocalDate.parse(d.date).dayOfWeek.name.take(3).lowercase().replaceFirstChar { it.uppercase() }, Modifier.padding(top = 6.dp),
                    fontSize = 11.sp, fontWeight = if (isToday) FontWeight.Bold else FontWeight.Normal,
                    color = if (isToday) Brand.Violet else MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
    }
    if (days.isEmpty()) Text("Bars appear after your PC syncs.", fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
}
