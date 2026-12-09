package app.tempus.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.DateRange
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import app.tempus.data.RBlock
import app.tempus.data.Snapshot
import app.tempus.data.ms
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.time.format.DateTimeFormatter

/** Schedule (owner's reference): a weekday strip, area filters, and the day as a timeline split into
 *  Morning / Afternoon / Evening. Tap a block to open its task or goal. */
@Composable
fun ScheduleScreen(snap: Snapshot, onAdd: () -> Unit, open: (Long?) -> Unit, openGoal: (String) -> Unit) {
    val zone = ZoneId.systemDefault()
    var day by remember { mutableStateOf(LocalDate.now()) }
    var area by remember { mutableStateOf<String?>(null) }
    val week = (0L..6L).map { LocalDate.now().plusDays(it - 1) }
    val blocks = snap.blocks.filter { it.kind != "routine" && it.status != "superseded" &&
        Instant.ofEpochMilli(ms(it.start_at)).atZone(zone).toLocalDate() == day && (area == null || it.area == area ||
        (it.task_id?.let { id -> snap.tasks[id]?.area } == area)) }.sortedBy { ms(it.start_at) }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).statusBarsPadding().padding(horizontal = 20.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp)) {
        Row(Modifier.fillMaxWidth().padding(top = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(day.format(DateTimeFormatter.ofPattern("EEE, MMMM d")), fontWeight = FontWeight.Medium, modifier = Modifier.weight(1f))
            CircleIcon(Icons.Filled.Add, "Add a task", onAdd, filled = true)
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("Task\nSchedule", fontSize = 34.sp, lineHeight = 38.sp, fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(1f))
            Row(Modifier.clip(RoundedCornerShape(50)).background(MaterialTheme.colorScheme.surface).padding(horizontal = 14.dp, vertical = 10.dp),
                verticalAlignment = Alignment.CenterVertically) {
                Icon(Icons.Filled.DateRange, null, modifier = Modifier.size(18.dp)); Spacer(Modifier.width(6.dp)); Text("This week", fontSize = 13.sp)
            }
        }
        Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            week.forEach { d ->
                val on = d == day
                val count = snap.blocks.count { it.kind != "routine" && Instant.ofEpochMilli(ms(it.start_at)).atZone(zone).toLocalDate() == d }
                Column(Modifier.width(52.dp).clip(RoundedCornerShape(26.dp)).background(if (on) Brand.Ink else MaterialTheme.colorScheme.surface)
                    .clickable { day = d }.padding(vertical = 10.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                    Text(d.format(DateTimeFormatter.ofPattern("EEE")), fontSize = 12.sp, color = if (on) Color.White else MaterialTheme.colorScheme.onSurfaceVariant)
                    Box(Modifier.padding(top = 6.dp).size(30.dp).clip(CircleShape).background(if (on) Color.White.copy(alpha = 0.15f) else MaterialTheme.colorScheme.surfaceVariant),
                        contentAlignment = Alignment.Center) { Text("${d.dayOfMonth}", fontWeight = FontWeight.SemiBold, color = if (on) Color.White else MaterialTheme.colorScheme.onSurface) }
                    Box(Modifier.padding(top = 6.dp).size(5.dp).clip(CircleShape).background(if (count > 0) Brand.Violet else Color.Transparent))
                }
            }
        }
        Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Pill("All", area == null) { area = null }
            listOf("work", "learning", "health", "home", "money", "people").forEach { a -> Pill(Areas.labels[a] ?: a, area == a) { area = a } }
        }
        val parts = listOf("☀️  Morning" to (0..11), "🌤  Afternoon" to (12..16), "🌙  Evening" to (17..23))
        if (blocks.isEmpty()) SoftCard(Modifier.fillMaxWidth()) {
            Text("Nothing planned${if (area != null) " in ${Areas.labels[area]}" else ""} on this day.", Modifier.padding(20.dp),
                color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        parts.forEach { (label, hours) ->
            val inPart = blocks.filter { Instant.ofEpochMilli(ms(it.start_at)).atZone(zone).hour in hours }
            if (inPart.isNotEmpty()) {
                Text(label, fontWeight = FontWeight.SemiBold, color = MaterialTheme.colorScheme.onSurfaceVariant)
                inPart.forEach { b -> TimelineCard(snap, b) { if (b.task_id != null) open(b.task_id) else b.goal_slug?.let(openGoal) } }
            }
        }
        Spacer(Modifier.height(110.dp))
    }
}

@Composable
private fun TimelineCard(snap: Snapshot, b: RBlock, onClick: () -> Unit) {
    val t = b.task_id?.let { snap.tasks[it] }
    val c = areaColor(t?.area ?: b.area)
    val mins = (ms(b.end_at) - ms(b.start_at)) / 60000
    SoftCard(Modifier.fillMaxWidth().clickable(onClick = onClick), radius = 22.dp) {
        Row(Modifier.padding(16.dp).height(IntrinsicSize.Min)) {
            Column(Modifier.width(58.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                Text(hm(b.start_at), fontWeight = FontWeight.Bold, fontSize = 16.sp)
                Box(Modifier.padding(vertical = 6.dp).width(2.dp).weight(1f).background(c.copy(alpha = 0.35f)))
                Text(hm(b.end_at), fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            Column(Modifier.padding(start = 12.dp).weight(1f), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text(b.title, fontWeight = FontWeight.SemiBold, fontSize = 16.sp, maxLines = 2, overflow = TextOverflow.Ellipsis)
                val why = t?.why?.ifBlank { null } ?: b.why.ifBlank { null }
                why?.let { Text(it, fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 2, overflow = TextOverflow.Ellipsis) }
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Box(Modifier.clip(RoundedCornerShape(50)).background(c.copy(alpha = 0.14f)).padding(horizontal = 10.dp, vertical = 4.dp)) {
                        Text(if (b.kind == "goal") "Goal" else Areas.labels[t?.area ?: b.area] ?: "Other", color = c, fontSize = 11.sp, fontWeight = FontWeight.SemiBold)
                    }
                    Text("$mins min", fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Spacer(Modifier.weight(1f))
                    val (st, sc) = when (b.status) { "active" -> "In progress" to Brand.Violet; "done" -> "Done" to Brand.Good; "paused" -> "Paused" to Tier1; else -> "" to Color.Transparent }
                    if (st.isNotEmpty()) Box(Modifier.clip(RoundedCornerShape(50)).background(sc).padding(horizontal = 10.dp, vertical = 4.dp)) {
                        Text(st, color = Color.White, fontSize = 11.sp, fontWeight = FontWeight.SemiBold)
                    }
                }
            }
        }
    }
}
