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
import androidx.compose.material.icons.automirrored.filled.ArrowForward
import androidx.compose.material.icons.filled.*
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
import app.tempus.data.Repository
import app.tempus.data.Snapshot
import app.tempus.data.ms
import kotlinx.coroutines.delay
import java.util.Calendar

/** Home: greeting, today's progress (the one glass card), the focus ring, the AI's one suggestion,
 *  the morning "are you in?", and today's tasks by state. Every task opens its page. */
@Composable
fun HomeScreen(repo: Repository, snap: Snapshot, act: (String, suspend () -> Unit) -> Unit, open: (Long?) -> Unit,
               onSettings: () -> Unit, onAdd: () -> Unit, onAllTasks: () -> Unit, onActivity: () -> Unit) {
    val now = rememberNow()
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).statusBarsPadding().padding(horizontal = 20.dp),
        verticalArrangement = Arrangement.spacedBy(18.dp)) {
        Header(repo, snap, onSettings, onAdd, onActivity)
        Text("Let's make\ntoday productive", fontSize = 32.sp, lineHeight = 38.sp, fontWeight = FontWeight.SemiBold)
        NotificationOptIn()
        ProgressGlass(snap, now)
        snap.current(now)?.let { FocusCard(repo, snap, it, now, act, open) }
        MorningPlan(repo, snap, now, act)
        snap.day?.let { YourDayCard(it, act, repeat = { items -> repo.repeatDay(items) }) { r, h, t, n -> repo.reviewDay(r, h, t, n) } }
        snap.nudge?.let { n ->
            NudgeCard(n, onOpenTask = { open(it) }, onUse = { sg -> act("Added to your free time") { repo.useFreeTime(n, sg) } },
                onChat = { act("Let's plan it in Chat") { repo.answerNudge(n.id, "accepted") }; UiRequests.chat.value = if (n.kind == "checkin") "Right now I'm " else "I'm free now. Help me plan how to use this time well." }) { a ->
                act("Thanks, noted") { repo.answerNudge(n.id, a) }
            }
        }
        TodayTasks(snap, now, open, onAllTasks)
        RewardCard(repo, snap, now, act)
        Spacer(Modifier.height(110.dp)) // room for the floating navigation
    }
}

@Composable
fun rememberNow(stepMs: Long = 15_000): Long {
    var now by remember { mutableLongStateOf(System.currentTimeMillis()) }
    LaunchedEffect(stepMs) { while (true) { now = System.currentTimeMillis(); delay(stepMs) } }
    return now
}

@Composable
private fun Header(repo: Repository, snap: Snapshot, onSettings: () -> Unit, onAdd: () -> Unit, onActivity: () -> Unit) {
    val h = Calendar.getInstance().get(Calendar.HOUR_OF_DAY)
    val name = repo.settings.email?.substringBefore("@")?.replaceFirstChar { it.uppercase() } ?: ""
    Row(Modifier.fillMaxWidth().padding(top = 8.dp), verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.size(46.dp).clip(CircleShape).background(androidx.compose.ui.graphics.Brush.linearGradient(listOf(Color(0xFFFFC38B), Color(0xFFFF8FB1))))
            .clickable(onClick = onSettings), contentAlignment = Alignment.Center) {
            Text(name.take(1).ifBlank { "T" }, color = Color.White, fontWeight = FontWeight.Bold, fontSize = 18.sp)
        }
        Column(Modifier.padding(start = 12.dp).weight(1f)) {
            Text(if (h < 12) "Good morning" else if (h < 18) "Good afternoon" else "Good evening", fontWeight = FontWeight.SemiBold, fontSize = 17.sp)
            Text(if (snap.pc.state == "online") "PC online · synced" else "PC offline · ${snap.pendingOps} waiting",
                fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        CircleIcon(Icons.Filled.Add, "Add a task", onAdd, filled = true)
        Spacer(Modifier.width(8.dp))
        CircleIcon(Icons.Filled.Notifications, "What Tempus did", onActivity, dot = snap.activity.isNotEmpty())
    }
}

@Composable
private fun ProgressGlass(snap: Snapshot, now: Long) {
    val today = snap.blocks.filter { it.kind != "routine" && sameDay(ms(it.start_at), now) }
    val done = today.count { it.status == "done" }
    val pending = today.count { it.status in setOf("planned", "active", "paused") }
    val pct = if (today.isEmpty()) 0f else done.toFloat() / today.size
    GlassCard(Modifier.fillMaxWidth()) {
        Text("Today's progress", Modifier.padding(start = 20.dp, top = 18.dp), fontWeight = FontWeight.SemiBold, fontSize = 16.sp)
        Row(Modifier.padding(20.dp), verticalAlignment = Alignment.CenterVertically) {
            Ring(pct, 116.dp, 16.dp) { Text("${(pct * 100).toInt()}%", fontSize = 24.sp, fontWeight = FontWeight.Bold) }
            Spacer(Modifier.width(18.dp))
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Stat(Icons.Filled.DateRange, "${today.size}", "Total blocks")
                Stat(Icons.Filled.CheckCircle, "$done", "Completed")
                Stat(Icons.Filled.Refresh, "$pending", "Pending")
                Stat(Icons.Filled.Star, "${snap.balance} min", "Earned")
            }
        }
    }
}

@Composable
private fun Stat(icon: androidx.compose.ui.graphics.vector.ImageVector, value: String, label: String) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.size(30.dp).clip(RoundedCornerShape(10.dp)).background(Color.White.copy(alpha = 0.8f)), contentAlignment = Alignment.Center) {
            Icon(icon, null, tint = Brand.Violet, modifier = Modifier.size(16.dp))
        }
        Column(Modifier.padding(start = 10.dp)) {
            Text(value, fontWeight = FontWeight.Bold, fontSize = 14.sp)
            Text(label, fontSize = 10.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

/** The focus ring (mobile reference): big countdown, and the controls you need mid-block. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun FocusCard(repo: Repository, snap: Snapshot, b: RBlock, now0: Long, act: (String, suspend () -> Unit) -> Unit, open: (Long?) -> Unit) {
    val now = rememberNow(1_000)
    val task = b.task_id?.let { snap.tasks[it] }
    val start = snap.startedAt[b.id] ?: ms(b.start_at)
    val end = ms(b.end_at)
    val left = (end - now).coerceAtLeast(0)
    val pct = 1f - left.toFloat() / (end - start).coerceAtLeast(1)
    val c = areaColor(task?.area ?: b.area)
    var sheet by remember { mutableStateOf<String?>(null) }
    SoftCard(Modifier.fillMaxWidth()) {
        Row(Modifier.padding(start = 20.dp, end = 12.dp, top = 16.dp), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text(if (b.status == "active") "Focus in progress" else if (b.kind == "goal") "Goal session" else "Starts now",
                    fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                Text(b.title, fontWeight = FontWeight.SemiBold, fontSize = 18.sp, maxLines = 2, overflow = TextOverflow.Ellipsis)
            }
            if (b.task_id != null) IconButton(onClick = { open(b.task_id) }) { Icon(Icons.Filled.Email, "Talk about this task", tint = Brand.Violet) }
        }
        Box(Modifier.fillMaxWidth().padding(vertical = 14.dp), contentAlignment = Alignment.Center) {
            Ring(pct, 210.dp, 16.dp, color = c, track = c.copy(alpha = 0.12f)) {
                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    Text("%d:%02d".format(left / 60000, (left / 1000) % 60), fontSize = 46.sp, fontWeight = FontWeight.Bold)
                    Text("until ${hm(b.end_at)}", fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
        }
        task?.checklist?.firstOrNull { !it.done }?.let {
            Text("Next step: ${it.title}", Modifier.padding(horizontal = 20.dp).align(Alignment.CenterHorizontally),
                fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
        if (b.task_id != null) Row(Modifier.fillMaxWidth().padding(16.dp), horizontalArrangement = Arrangement.spacedBy(12.dp, Alignment.CenterHorizontally)) {
            RoundControl("+10") { act("10 more minutes") { repo.extend(b, 10) } }
            if (b.status == "planned") RoundControl("▶", big = true) { act("Started") { repo.start(b) } }
            else RoundControl("❚❚", big = true) { sheet = "pause" }
            RoundControl("✓") { sheet = "done" }
        }
    }
    when (sheet) {
        "pause" -> ChoiceSheet("Why are you pausing?", "Honest reasons help Tempus plan better.",
            listOf("lost_focus", "sleepy", "urgent_work", "blocked"), { sheet = null }) { r -> sheet = null; act("Paused") { repo.pause(b, r, "later", "", snap.startedAt[b.id]) } }
        "done" -> ChoiceSheet("How did it go?", "Finishing at least half the block earns unlock minutes.",
            listOf("balanced", "easy", "hard", "unexpected"), { sheet = null }) { d -> sheet = null; act("Done, nice work") { repo.complete(b, d, true, snap.startedAt[b.id]) } }
    }
}

@Composable
private fun RoundControl(label: String, big: Boolean = false, onClick: () -> Unit) {
    Box(Modifier.size(if (big) 64.dp else 52.dp).clip(CircleShape).background(if (big) Brand.Ink else MaterialTheme.colorScheme.surfaceVariant)
        .clickable(onClick = onClick), contentAlignment = Alignment.Center) {
        Text(label, color = if (big) Color.White else MaterialTheme.colorScheme.onSurface, fontWeight = FontWeight.Bold, fontSize = if (big) 20.sp else 15.sp)
    }
}

/** Morning: Tempus planned the day; it asks if you're in (or opens the chat to adjust). */
@Composable
private fun MorningPlan(repo: Repository, snap: Snapshot, now: Long, act: (String, suspend () -> Unit) -> Unit) {
    val day = snap.day ?: return
    val prefs = remember { repo.settings }
    val key = "accepted_${day.date}"
    var accepted by remember(day.date) { mutableStateOf(prefs.flag(key)) }
    val hour = Calendar.getInstance().get(Calendar.HOUR_OF_DAY)
    if (accepted || hour >= 14 || day.blocks == 0) return
    SoftCard(Modifier.fillMaxWidth(), color = Brand.Violet) {
        Column(Modifier.padding(20.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text("✨ Tempus planned your day", color = Color.White.copy(alpha = 0.85f), fontSize = 13.sp)
            Text(day.summary, color = Color.White, fontSize = 15.sp)
            day.experiment?.let { Text("🧪 ${it.label}", color = Color.White.copy(alpha = 0.85f), fontSize = 12.sp) }
            Text("Are you in?", color = Color.White, fontWeight = FontWeight.Bold, fontSize = 18.sp)
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                Button(onClick = { prefs.setFlag(key); accepted = true; act("Let's go") { repo.acceptDay(day.summary) } },
                    colors = ButtonDefaults.buttonColors(containerColor = Color.White, contentColor = Brand.Violet)) { Text("I'm in") }
                OutlinedButton(onClick = { UiRequests.chat.value = "Let's adjust today's plan: " }, border = androidx.compose.foundation.BorderStroke(1.dp, Color.White),
                    colors = ButtonDefaults.outlinedButtonColors(contentColor = Color.White)) { Text("Adjust") }
            }
        }
    }
}

@Composable
private fun TodayTasks(snap: Snapshot, now: Long, open: (Long?) -> Unit, onAll: () -> Unit) {
    val today = snap.blocks.filter { it.kind != "routine" && it.task_id != null && sameDay(ms(it.start_at), now) }
    val groups = listOf(
        "To do" to today.filter { it.status == "planned" },
        "In progress" to today.filter { it.status in setOf("active", "paused") },
        "Done" to today.filter { it.status == "done" },
    )
    var sel by remember { mutableIntStateOf(0) }
    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("Today's tasks", fontWeight = FontWeight.SemiBold, fontSize = 18.sp, modifier = Modifier.weight(1f))
            TextButton(onClick = onAll) { Text("View all") }
        }
        Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            groups.forEachIndexed { i, (label, list) -> Pill(label, sel == i, list.size) { sel = i } }
        }
        val list = groups[sel].second
        if (list.isEmpty()) Text("Nothing here.", color = MaterialTheme.colorScheme.onSurfaceVariant)
        list.forEach { b -> TaskCard(snap, b) { open(b.task_id) } }
    }
}

@Composable
fun TaskCard(snap: Snapshot, b: RBlock, onClick: () -> Unit) {
    val t = b.task_id?.let { snap.tasks[it] }
    val c = areaColor(t?.area ?: b.area)
    val (pLabel, pColor) = when ((t?.importance ?: 3).coerceIn(3, 5)) { 5 -> "Must happen" to Tier1; 4 -> "High priority" to Color(0xFFF08A24); else -> "Normal" to Brand.Muted }
    SoftCard(Modifier.fillMaxWidth().clickable(onClick = onClick), radius = 22.dp) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Row(Modifier.clip(RoundedCornerShape(50)).background(pColor.copy(alpha = 0.10f)).padding(horizontal = 10.dp, vertical = 4.dp),
                    verticalAlignment = Alignment.CenterVertically) {
                    Box(Modifier.size(6.dp).clip(CircleShape).background(pColor)); Spacer(Modifier.width(6.dp))
                    Text(if (t?.fixed == true) "📌 Fixed · $pLabel" else pLabel, fontSize = 11.sp, color = pColor, fontWeight = FontWeight.Medium)
                }
                Spacer(Modifier.weight(1f))
                Box(Modifier.size(34.dp).clip(CircleShape).background(MaterialTheme.colorScheme.surfaceVariant), contentAlignment = Alignment.Center) {
                    Icon(Icons.AutoMirrored.Filled.ArrowForward, "Open", modifier = Modifier.size(16.dp))
                }
            }
            Text(b.title, fontWeight = FontWeight.SemiBold, fontSize = 17.sp, maxLines = 2, overflow = TextOverflow.Ellipsis)
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("🕒 ${hm(b.start_at)} – ${hm(b.end_at)}", fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.weight(1f))
                Box(Modifier.clip(RoundedCornerShape(50)).background(c.copy(alpha = 0.14f)).padding(horizontal = 10.dp, vertical = 4.dp)) {
                    Text(Areas.labels[t?.area ?: b.area] ?: "Other", color = c, fontSize = 11.sp, fontWeight = FontWeight.SemiBold)
                }
            }
            t?.checklist?.takeIf { it.isNotEmpty() }?.let { steps ->
                LinearProgressIndicator(progress = { steps.count { it.done }.toFloat() / steps.size }, Modifier.fillMaxWidth().height(5.dp).clip(RoundedCornerShape(3.dp)),
                    color = c, trackColor = c.copy(alpha = 0.12f))
            }
        }
    }
}

fun sameDay(a: Long, b: Long): Boolean {
    val z = java.time.ZoneId.systemDefault()
    return java.time.Instant.ofEpochMilli(a).atZone(z).toLocalDate() == java.time.Instant.ofEpochMilli(b).atZone(z).toLocalDate()
}
