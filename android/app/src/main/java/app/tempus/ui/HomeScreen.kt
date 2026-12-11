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

/** Home, as tiles: the block you're in (lit in its status colour), four stat tiles (progress, next up,
 *  missed, earned), the morning "are you in?", the AI's one suggestion, and today's tasks by state.
 *  Every task opens its page. Status colours: Brand.kt (Status). */
@Composable
fun HomeScreen(repo: Repository, snap: Snapshot, act: (String, suspend () -> Unit) -> Unit, open: (Long?) -> Unit,
               onSettings: () -> Unit, onSync: () -> Unit, onAllTasks: () -> Unit, onActivity: () -> Unit) {
    val now = rememberNow()
    Box(Modifier.fillMaxSize()) {
    SpaceBackdrop()
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).statusBarsPadding().padding(horizontal = 20.dp),
        verticalArrangement = Arrangement.spacedBy(18.dp)) {
        Header(repo, snap, onSettings, onSync, onActivity)
        SkyDome(snap.blocks, now, lat = snap.appearance.sky?.lat, lon = snap.appearance.sky?.lon)
        NotificationOptIn()
        FullScreenCheck(repo)
        if (snap.pc.schema_behind.isNotEmpty() || repo.settings.missingTables.isNotBlank() || repo.settings.blockedOps.isNotBlank()) StatusCard(Status.Paused, Modifier.fillMaxWidth()) {
            Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text("Your Supabase needs an update", fontWeight = FontWeight.SemiBold, color = Status.Paused)
                Text("Some newer features can't sync yet. On your PC run:  tempus supabase push", fontSize = 13.sp)
            }
        }
        (snap.current(now) ?: snap.paused(now))?.let { FocusCard(repo, snap, it, now, act, open) }
        StatTiles(snap, now, open)
        MorningPlan(repo, snap, now, act)
        snap.day?.let { YourDayCard(it, act, repeat = { items -> repo.repeatDay(items) }) { r, h, t, n -> repo.reviewDay(r, h, t, n) } }
        snap.nudge?.let { n ->
            NudgeCard(n, onOpenTask = { open(it) }, onUse = { sg -> act("Added to your free time") { repo.useFreeTime(n, sg) } },
                onWhy = { r -> act("Thanks. Tempus will plan around it") { repo.skipBlock(n.block_id, n.task_id, r) } },
                onChat = { act("Let's plan it in Chat") { repo.answerNudge(n.id, "accepted") }; UiRequests.chat.value = if (n.kind == "checkin") "Right now I'm " else "I'm free now. Help me plan how to use this time well." }) { a ->
                act("Thanks, noted") { repo.answerNudge(n.id, a) }
            }
        }
        TodayTasks(snap, now, open, onAllTasks)
        RewardCard(repo, snap, now, act)
        Spacer(Modifier.height(110.dp)) // room for the floating navigation
    }
    }
}

@Composable
fun rememberNow(stepMs: Long = 15_000): Long {
    var now by remember { mutableLongStateOf(System.currentTimeMillis()) }
    LaunchedEffect(stepMs) { while (true) { now = System.currentTimeMillis(); delay(stepMs) } }
    return now
}

@Composable
private fun Header(repo: Repository, snap: Snapshot, onSettings: () -> Unit, onSync: () -> Unit, onActivity: () -> Unit) {
    val h = Calendar.getInstance().get(Calendar.HOUR_OF_DAY)
    val name = repo.settings.email?.substringBefore("@")?.replaceFirstChar { it.uppercase() } ?: ""
    Row(Modifier.fillMaxWidth().padding(top = 8.dp), verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.size(46.dp).clip(CircleShape).background(androidx.compose.ui.graphics.Brush.linearGradient(listOf(Color(0xFFFFC38B), Color(0xFFFF8FB1))))
            .clickable(onClick = onSettings), contentAlignment = Alignment.Center) {
            Text(name.take(1).ifBlank { "T" }, color = Color.White, fontWeight = FontWeight.Bold, fontSize = 18.sp)
        }
        Column(Modifier.padding(start = 12.dp).weight(1f).clickable(onClick = onSync)) {
            Text(if (h < 12) "Good morning" else if (h < 18) "Good afternoon" else "Good evening", fontWeight = FontWeight.SemiBold, fontSize = 17.sp)
            Text(when {
                    repo.settings.lastSyncError.isNotBlank() -> "Can't reach Supabase · tap to check"
                    snap.pc.state == "online" -> "PC online · synced"
                    else -> "PC offline · ${snap.pendingOps} waiting"
                }, fontSize = 12.sp, color = if (repo.settings.lastSyncError.isNotBlank()) Status.Missed else MaterialTheme.colorScheme.onSurfaceVariant)
        }
        // PC sync: status, every link phone ↔ PC, and Sync now (adding a task is the + in the tab bar)
        CircleIcon(Icons.Filled.Refresh, "PC sync", onSync,
            dot = repo.settings.lastSyncError.isNotBlank() || snap.pc.state != "online" || repo.settings.blockedOps.isNotBlank())
        Spacer(Modifier.width(8.dp))
        CircleIcon(Icons.Filled.Notifications, "What Tempus did", onActivity, dot = snap.activity.isNotEmpty())
    }
}

/** Four tiles, two by two: today's progress, what's next, what was missed, what you earned. */
@Composable
private fun StatTiles(snap: Snapshot, now: Long, open: (Long?) -> Unit) {
    val today = snap.blocks.filter { it.kind != "routine" && sameDay(ms(it.start_at), now) }
    val done = today.count { it.status == "done" }
    val missed = today.filter { Status.of(it, now) == Status.Missed }
    val next = snap.upcoming(now).firstOrNull()
    val pct = if (today.isEmpty()) 0f else done.toFloat() / today.size
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Tile(Modifier.weight(1f), "TODAY", Brand.Violet) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Ring(pct, 54.dp, 7.dp, color = Status.Progress) { Text("${(pct * 100).toInt()}%", fontSize = 12.sp, fontWeight = FontWeight.Bold) }
                    Text("$done of ${today.size}\nblocks done", Modifier.padding(start = 10.dp), fontSize = 13.sp, lineHeight = 17.sp)
                }
            }
            Tile(Modifier.weight(1f).clickable(enabled = next?.task_id != null) { open(next?.task_id) }, "NEXT UP", Status.Planned) {
                Text(next?.title ?: "Nothing planned", fontWeight = FontWeight.SemiBold, maxLines = 2, overflow = TextOverflow.Ellipsis)
                next?.let { Text("${hm(it.start_at)} – ${hm(it.end_at)}", fontSize = 12.sp, color = Status.Planned) }
            }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Tile(Modifier.weight(1f).clickable(enabled = missed.isNotEmpty()) { open(missed.firstOrNull()?.task_id) }, "MISSED", Status.Missed) {
                Text("${missed.size}", fontSize = 26.sp, fontWeight = FontWeight.Bold, color = if (missed.isEmpty()) Brand.Muted else Status.Missed)
                Text(missed.firstOrNull()?.title ?: "Nothing missed", fontSize = 12.sp, color = Brand.Muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
            Tile(Modifier.weight(1f), "EARNED", Status.Paused) {
                Text("${snap.balance}", fontSize = 26.sp, fontWeight = FontWeight.Bold)
                Text("unlock minutes", fontSize = 12.sp, color = Brand.Muted)
            }
        }
    }
}

@Composable
private fun Tile(modifier: Modifier, label: String, color: Color, content: @Composable ColumnScope.() -> Unit) {
    SoftCard(modifier.heightIn(min = 104.dp)) {
        Box(Modifier.fillMaxWidth().height(2.dp).background(color))
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(label, fontSize = 10.sp, fontWeight = FontWeight.SemiBold, letterSpacing = 1.sp, color = color)
            content()
        }
    }
}

@Composable
private fun FocusCard(repo: Repository, snap: Snapshot, b: RBlock, now0: Long, act: (String, suspend () -> Unit) -> Unit, open: (Long?) -> Unit) {
    val now = rememberNow(1_000)
    val task = b.task_id?.let { snap.tasks[it] }
    val start = snap.startedAt[b.id] ?: ms(b.start_at)
    val end = ms(b.end_at)
    val paused = b.status == "paused"
    // paused: the countdown stops where it was (the PC moves the rest of the task to a later block)
    val pausedAt = remember(b.id, paused) { if (paused) now else 0L }
    val left = (end - (if (paused) pausedAt else now)).coerceAtLeast(0)
    val pct = 1f - left.toFloat() / (end - start).coerceAtLeast(1)
    val c = Status.of(b, now)  // green running, cyan about to start, amber paused
    var sheet by remember { mutableStateOf<String?>(null) }
    StatusCard(c, Modifier.fillMaxWidth()) {
        Row(Modifier.padding(start = 20.dp, end = 12.dp, top = 16.dp), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text(when { paused -> "PAUSED"; b.status == "active" -> "IN PROGRESS"; b.kind == "goal" -> "GOAL SESSION"; else -> "STARTS NOW" },
                    fontSize = 11.sp, fontWeight = FontWeight.SemiBold, letterSpacing = 1.sp, color = c)
                Text(b.title, fontWeight = FontWeight.SemiBold, fontSize = 18.sp, maxLines = 2, overflow = TextOverflow.Ellipsis)
            }
            if (b.task_id != null) IconButton(onClick = { open(b.task_id) }) { Icon(Icons.Filled.Email, "Talk about this task", tint = Brand.Violet) }
        }
        Box(Modifier.fillMaxWidth().padding(vertical = 14.dp), contentAlignment = Alignment.Center) {
            Ring(pct, 210.dp, 16.dp, color = c, track = c.copy(alpha = 0.14f)) {
                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    Text("%d:%02d".format(left / 60000, (left / 1000) % 60), fontSize = 46.sp, fontWeight = FontWeight.Bold)
                    Text(if (paused) "paused" else "until ${hm(b.end_at)}", fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
        }
        task?.checklist?.firstOrNull { !it.done }?.let {
            Text("Next step: ${it.title}", Modifier.padding(horizontal = 20.dp).align(Alignment.CenterHorizontally),
                fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
        if (b.task_id != null) Row(Modifier.fillMaxWidth().padding(16.dp), horizontalArrangement = Arrangement.spacedBy(12.dp, Alignment.CenterHorizontally)) {
            RoundControl("+10") { act("10 more minutes") { repo.extend(b, 10) } }
            when (b.status) {
                "planned" -> RoundControl("▶", big = true) { act("Started") { repo.start(b) } }
                "paused" -> RoundControl("▶", big = true) {
                    val next = snap.resumeTarget(b, System.currentTimeMillis())
                    if (next != null) act("Resumed") { repo.start(next) } else act("Your PC is moving the rest; it shows up after the next sync") {}
                }
                else -> RoundControl("❚❚", big = true) { sheet = "pause" }
            }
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
        Text(label, color = if (big) Brand.OnInk else MaterialTheme.colorScheme.onSurface, fontWeight = FontWeight.Bold, fontSize = if (big) 20.sp else 15.sp)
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
    SoftCard(Modifier.fillMaxWidth(), color = Color(0xFF0F3D28)) {
        Column(Modifier.padding(20.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text("✨ Tempus planned your day", color = Color.White.copy(alpha = 0.85f), fontSize = 13.sp)
            Text(day.summary, color = Color.White, fontSize = 15.sp)
            day.experiment?.let { Text("🧪 ${it.label}", color = Color.White.copy(alpha = 0.85f), fontSize = 12.sp) }
            Text("Are you in?", color = Color.White, fontWeight = FontWeight.Bold, fontSize = 18.sp)
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                Button(onClick = { prefs.setFlag(key); accepted = true; act("Let's go") { repo.acceptDay(day.summary) } },
                    colors = ButtonDefaults.buttonColors(containerColor = Brand.Violet, contentColor = Brand.OnAccent)) { Text("I'm in") }
                OutlinedButton(onClick = { UiRequests.chat.value = "Let's adjust today's plan: " }, border = androidx.compose.foundation.BorderStroke(1.dp, Color.White),
                    colors = ButtonDefaults.outlinedButtonColors(contentColor = Color.White)) { Text("Adjust") }
            }
        }
    }
}

@Composable
private fun TodayTasks(snap: Snapshot, now: Long, open: (Long?) -> Unit, onAll: () -> Unit) {
    // tasks and goal sessions (a goal's slot is part of today too)
    val today = snap.blocks.filter { it.kind != "routine" && (it.task_id != null || it.kind == "goal") && sameDay(ms(it.start_at), now) }
    val groups = listOf(
        "To do" to today.filter { Status.of(it, now) == Status.Planned },
        "In progress" to today.filter { it.status in setOf("active", "paused") },
        "Missed" to today.filter { Status.of(it, now) == Status.Missed },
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
        list.forEach { b -> TaskCard(snap, b) { if (b.task_id != null) open(b.task_id) else b.goal_slug?.let { UiRequests.goal.value = it } } }
    }
}

@Composable
fun TaskCard(snap: Snapshot, b: RBlock, onClick: () -> Unit) {
    val t = b.task_id?.let { snap.tasks[it] }
    val c = areaColor(t?.area ?: b.area)
    val st = Status.of(b)
    val (pLabel, pColor) = when ((t?.importance ?: 3).coerceIn(3, 5)) { 5 -> "Must happen" to Tier1; 4 -> "High priority" to Color(0xFFF08A24); else -> "Normal" to Brand.Muted }
    SoftCard(Modifier.fillMaxWidth().clickable(onClick = onClick), radius = 16.dp, border = st.copy(alpha = 0.35f)) {
        Row(Modifier.height(IntrinsicSize.Min)) {
        Box(Modifier.width(4.dp).fillMaxHeight().background(st))
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(Status.label(b).uppercase(), fontSize = 10.sp, fontWeight = FontWeight.SemiBold, letterSpacing = 1.sp, color = st)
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
                    color = st, trackColor = Brand.Raised)
            }
        }
        }
    }
}

fun sameDay(a: Long, b: Long): Boolean {
    val z = java.time.ZoneId.systemDefault()
    return java.time.Instant.ofEpochMilli(a).atZone(z).toLocalDate() == java.time.Instant.ofEpochMilli(b).atZone(z).toLocalDate()
}


/** Block-start alarms need "full-screen" permission (Android 14+ can switch it off): without it they're only a
 *  banner. Shown on Home until it's allowed; re-checked when you come back from the settings screen. */
@Composable
private fun FullScreenCheck(repo: Repository) {
    val ctx = androidx.compose.ui.platform.LocalContext.current
    var allowed by remember { mutableStateOf(app.tempus.live.Reminders.canFullScreen(ctx)) }
    val lifecycle = androidx.lifecycle.compose.LocalLifecycleOwner.current
    DisposableEffect(lifecycle) {
        val obs = androidx.lifecycle.LifecycleEventObserver { _, e ->
            if (e == androidx.lifecycle.Lifecycle.Event.ON_RESUME) allowed = app.tempus.live.Reminders.canFullScreen(ctx)
        }
        lifecycle.lifecycle.addObserver(obs)
        onDispose { lifecycle.lifecycle.removeObserver(obs) }
    }
    if (allowed || repo.settings.startAlarm == "off") return
    StatusCard(Status.Paused, Modifier.fillMaxWidth()) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text("Alarms can't pop up on your screen", fontWeight = FontWeight.SemiBold, color = Status.Paused)
            Text("Android has full-screen alarms off for Tempus, so a block start is only a small banner. Allow it so the alarm shows over everything with Start, Snooze and Stop.", fontSize = 13.sp)
            androidx.compose.material3.OutlinedButton(onClick = {
                ctx.startActivity(android.content.Intent("android.settings.MANAGE_APP_USE_FULL_SCREEN_INTENT",
                    android.net.Uri.parse("package:" + ctx.packageName)).addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK))
            }) { Text("Allow full-screen alarms") }
        }
    }
}
