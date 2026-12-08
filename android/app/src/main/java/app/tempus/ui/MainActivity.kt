package app.tempus.ui

import android.content.Intent
import android.os.Bundle
import android.provider.Settings as SysSettings
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.animateContentSize
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.animateIntAsState
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.tempus.blocker.FocusPolicy
import app.tempus.data.*
import app.tempus.sync.SyncWorker
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter

private val HM = DateTimeFormatter.ofPattern("HH:mm").withZone(ZoneId.systemDefault())
private fun hm(iso: String) = HM.format(Instant.ofEpochMilli(ms(iso)))
private fun label(s: String) = s.replace('_', ' ').replaceFirstChar { it.uppercase() }

class MainActivity : ComponentActivity() {
    private val openTask = mutableStateOf<Long?>(null)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        val repo = Repository.get(this)
        openTask.value = intent.getLongExtra(EXTRA_TASK, -1).takeIf { it > 0 }
        UiRequests.take(intent)
        setContent { TempusTheme { Surface(Modifier.fillMaxSize()) { Root(repo, openTask) } } }
    }

    override fun onNewIntent(intent: Intent) { // from the intercept screen: "Back to my task"
        super.onNewIntent(intent)
        intent.getLongExtra(EXTRA_TASK, -1).takeIf { it > 0 }?.let { openTask.value = it }
        UiRequests.take(intent)
    }

    companion object {
        const val EXTRA_TASK = "task_id"
        const val EXTRA_PAUSE = "pause"        // from the notification: ask the pause reason here
        const val EXTRA_QUICK_ADD = "quick_add" // from the widget: one-field capture
    }
}

/** Requests that arrive from outside the app (notification, widgets) for the screens to act on. */
object UiRequests {
    val goal = mutableStateOf<String?>(null) // goal page open on the phone
    val chat = mutableStateOf<String?>(null) // open the Chat tab with this text ready to send
    val pause = mutableStateOf(false)
    val quickAdd = mutableStateOf(false)
    fun take(intent: Intent) {
        if (intent.getBooleanExtra(MainActivity.EXTRA_PAUSE, false)) pause.value = true
        if (intent.getBooleanExtra(MainActivity.EXTRA_QUICK_ADD, false)) quickAdd.value = true
    }
}

@Composable
private fun Root(repo: Repository, openTask: MutableState<Long?>) {
    var signedIn by remember { mutableStateOf(repo.settings.configured && repo.settings.signedIn) }
    AnimatedContent(signedIn, transitionSpec = { fadeIn() togetherWith fadeOut() }, label = "root") { inside ->
        if (!inside) Login(repo) { signedIn = true } else Main(repo, openTask) { signedIn = false }
    }
}

// ------------------------------------------------------------------------------------ sign-in
@Composable
private fun Login(repo: Repository, onDone: () -> Unit) {
    val s = repo.settings
    var email by remember { mutableStateOf(s.email ?: "") }
    var pass by remember { mutableStateOf("") }
    var error by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    // Relay address + public key are baked in at build time from Tempus's .env: the phone only asks for your login.
    val needsConnection = !s.configured
    val scope = rememberCoroutineScope()
    val ctx = LocalContext.current
    Column(
        Modifier.fillMaxSize().systemBarsPadding().padding(24.dp).verticalScroll(rememberScrollState()),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Spacer(Modifier.height(32.dp))
        Icon(Icons.Filled.DateRange, null, Modifier.size(48.dp), tint = MaterialTheme.colorScheme.primary)
        Text("Tempus", style = MaterialTheme.typography.displaySmall, fontWeight = FontWeight.SemiBold)
        Text("Your plan, in your pocket. Sign in with the phone login you allowed on the PC.",
            style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        OutlinedTextField(email, { email = it }, label = { Text("Email") }, singleLine = true, modifier = Modifier.fillMaxWidth())
        OutlinedTextField(pass, { pass = it }, label = { Text("Password") }, singleLine = true,
            visualTransformation = PasswordVisualTransformation(), modifier = Modifier.fillMaxWidth())
        if (needsConnection) Text("This build doesn't know your Tempus relay. On the PC run `tempus supabase setup`, then rebuild the app.",
            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
        error?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
        Button(
            enabled = !busy && !needsConnection && email.isNotBlank() && pass.isNotBlank(), modifier = Modifier.fillMaxWidth().height(52.dp),
            onClick = {
                busy = true; error = null
                scope.launch {
                    try { repo.signIn(email.trim(), pass); SyncWorker.now(ctx); onDone() }
                    catch (e: Exception) { error = e.message } finally { busy = false }
                }
            },
        ) { if (busy) CircularProgressIndicator(Modifier.size(20.dp), strokeWidth = 2.dp) else Text("Sign in") }
    }
}

// ------------------------------------------------------------------------------------ shell
private enum class Tab(val title: String) { Today("Today"), Chat("Chat"), Plans("Tasks"), Settings("Settings") }

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun Main(repo: Repository, openTask: MutableState<Long?>, onSignedOut: () -> Unit) {
    val snap by repo.snapshot.collectAsStateWithLifecycle(Snapshot())
    var tab by rememberSaveable { mutableStateOf(Tab.Today) }
    var now by remember { mutableLongStateOf(System.currentTimeMillis()) }
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    val snackbar = remember { SnackbarHostState() }
    LaunchedEffect(Unit) { while (true) { now = System.currentTimeMillis(); delay(15_000) } }
    LaunchedEffect(UiRequests.chat.value) { if (UiRequests.chat.value != null) tab = Tab.Chat }
    LaunchedEffect(snap) { repo.refreshSurfaces() } // blocker, live notification and widgets follow every change
    // Every action is queued locally first, so it works offline; the snackbar says where it stands.
    val act: (String, suspend () -> Unit) -> Unit = { msg, block ->
        scope.launch {
            block(); SyncWorker.now(ctx)
            snackbar.showSnackbar(if (snap.pc.state == "online") msg else "$msg · reaches your PC when it's online")
        }
    }
    if (UiRequests.quickAdd.value) QuickAdd(onDismiss = { UiRequests.quickAdd.value = false }) { text ->
        UiRequests.quickAdd.value = false
        tab = Tab.Chat
        act("Sent to Tempus; it will ask what it needs") { repo.chat(text) }
    }
        UiRequests.goal.value?.let { slug ->
        androidx.activity.compose.BackHandler { UiRequests.goal.value = null }
        GoalScreen(repo, snap, slug, snackbar, act, onBack = { UiRequests.goal.value = null }) { openTask.value = it; UiRequests.goal.value = null }
        return
    }
    val taskId = openTask.value
    if (taskId != null) {
        androidx.activity.compose.BackHandler { openTask.value = null }
        TaskScreen(repo, snap, taskId, snackbar, act) { openTask.value = null }
        return
    }
    val open: (Long?) -> Unit = { id -> if (id != null) openTask.value = id }
    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text(tab.title, fontWeight = FontWeight.SemiBold) },
                actions = {
                    StatusPill(snap)
                    IconButton(onClick = { SyncWorker.now(ctx); scope.launch { snackbar.showSnackbar("Syncing…") } }) {
                        Icon(Icons.Filled.Refresh, "Sync now")
                    }
                },
            )
        },
        snackbarHost = { SnackbarHost(snackbar) },
        bottomBar = {
            NavigationBar {
                Tab.entries.forEach { t ->
                    NavigationBarItem(
                        selected = tab == t, onClick = { tab = t }, label = { Text(t.title) },
                        icon = {
                            val icon = when (t) {
                                Tab.Today -> Icons.Filled.Home; Tab.Chat -> Icons.Filled.Face
                                Tab.Plans -> Icons.Filled.DateRange; Tab.Settings -> Icons.Filled.Settings
                            }
                            val badge = if (t == Tab.Plans) snap.strategies.size + snap.freeTime.size else 0
                            BadgedBox(badge = { if (badge > 0) Badge { Text("$badge") } }) { Icon(icon, null) }
                        },
                    )
                }
            }
        },
    ) { pad ->
        AnimatedContent(tab, transitionSpec = { fadeIn() togetherWith fadeOut() }, label = "tab", modifier = Modifier.padding(pad)) { t: Tab ->
            if (t == Tab.Chat) { ChatTab(repo, snap, act); return@AnimatedContent }
            Column(
                Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp, vertical = 8.dp),
                verticalArrangement = Arrangement.spacedBy(16.dp),
            ) {
                when (t) {
                    Tab.Today -> Today(repo, snap, now, act, open)
                    Tab.Plans -> Plans(repo, snap, act, open)
                    Tab.Settings -> SettingsScreen(repo, snap) { repo.settings.signOut(); onSignedOut() }
                    Tab.Chat -> Unit // rendered above with its own composer
                }
                Spacer(Modifier.height(24.dp))
            }
        }
    }
}

@Composable
private fun StatusPill(snap: Snapshot) {
    val online = snap.pc.state == "online"
    Row(
        Modifier.clip(RoundedCornerShape(50)).background(MaterialTheme.colorScheme.surfaceVariant).padding(horizontal = 10.dp, vertical = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(Modifier.size(8.dp).clip(CircleShape).background(if (online) Tier3 else MaterialTheme.colorScheme.outline))
        Spacer(Modifier.width(6.dp))
        Text(if (online) "PC online" else "PC offline", style = MaterialTheme.typography.labelMedium)
        if (snap.pendingOps > 0) Text(" · ${snap.pendingOps} queued", style = MaterialTheme.typography.labelMedium)
    }
}

@Composable
private fun SectionTitle(text: String, trailing: String? = null) {
    Row(verticalAlignment = Alignment.Bottom) {
        Text(text, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(1f))
        trailing?.let { Text(it, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant) }
    }
}

@Composable
private fun EmptyHint(text: String) =
    Text(text, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)

// ------------------------------------------------------------------------------------ Today
@Composable
private fun Today(repo: Repository, snap: Snapshot, now: Long, act: (String, suspend () -> Unit) -> Unit, open: (Long?) -> Unit) {
    NotificationOptIn()
    snap.day?.let { YourDayCard(it, act, repeat = { items -> repo.repeatDay(items) }) { r, h, t, n -> repo.reviewDay(r, h, t, n) } }
    snap.nudge?.let { n ->
        NudgeCard(n, onOpenTask = { open(it) }, onUse = { sg -> act("Added to your free time") { repo.useFreeTime(n, sg) } },
            onChat = {
                val until = n.gap_end?.let { " until " + java.time.format.DateTimeFormatter.ofPattern("HH:mm").withZone(java.time.ZoneId.systemDefault()).format(java.time.Instant.ofEpochMilli(ms(it))) } ?: ""
                act("Let's plan it in Chat") { repo.answerNudge(n.id, "accepted") }
                UiRequests.chat.value = "I'm free$until. Help me plan how to use this time well."
            }) { a ->
            act("Thanks, noted") { repo.answerNudge(n.id, a) }
        }
    }
    val cur = snap.current(now)
    if (cur == null) {
        Card(Modifier.fillMaxWidth()) {
            Column(Modifier.padding(20.dp)) {
                Text("Nothing scheduled right now", style = MaterialTheme.typography.titleMedium)
                val next = snap.upcoming(now).firstOrNull()
                EmptyHint(next?.let { "Next: ${it.title} at ${hm(it.start_at)}" } ?: "Your day is clear.")
            }
        }
    } else CurrentBlock(repo, snap, cur, now, act, open)
    RewardCard(repo, snap, now, act)
    val upcoming = snap.upcoming(now).take(8)
    SectionTitle("Coming up", if (upcoming.isEmpty()) null else "${upcoming.size} blocks")
    if (upcoming.isEmpty()) EmptyHint("No more blocks today.")
    upcoming.forEach { b -> TimelineRow(b, snap) { if (b.kind == "goal" && b.goal_slug != null) UiRequests.goal.value = b.goal_slug else open(b.task_id) } }
    ActivityFeed(snap, open)
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun CurrentBlock(repo: Repository, snap: Snapshot, b: RBlock, now: Long, act: (String, suspend () -> Unit) -> Unit, open: (Long?) -> Unit) {
    val task = b.task_id?.let { snap.tasks[it] }
    val total = (ms(b.end_at) - ms(b.start_at)).coerceAtLeast(1)
    val left = (ms(b.end_at) - now).coerceAtLeast(0)
    val progress by animateFloatAsState(1f - left.toFloat() / total, label = "progress")
    var sheet by remember { mutableStateOf<String?>(null) }
    var celebrate by remember { mutableIntStateOf(0) }
    LaunchedEffect(UiRequests.pause.value) { if (UiRequests.pause.value && b.status == "active") { sheet = "pause"; UiRequests.pause.value = false } }
    val accent = areaColor(task?.area ?: b.area)
    ElevatedCard(Modifier.fillMaxWidth().animateContentSize(),
        colors = CardDefaults.elevatedCardColors(containerColor = androidx.compose.ui.graphics.lerp(MaterialTheme.colorScheme.surface, accent, 0.07f))) {
        Column(Modifier.padding(20.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    AssistChip(onClick = {}, label = { Text(if (b.status == "active") "In progress" else if (b.kind == "goal") "Goal slot" else "Now") },
                        leadingIcon = { Box(Modifier.size(8.dp).clip(CircleShape).background(accent)) })
                    Text(b.title, style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.SemiBold)
                    Text("${hm(b.start_at)} – ${hm(b.end_at)}", color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                Box(contentAlignment = Alignment.Center) {
                    CircularProgressIndicator(progress = { progress }, Modifier.size(76.dp), color = accent, strokeWidth = 6.dp,
                        trackColor = accent.copy(alpha = 0.15f))
                    Column(horizontalAlignment = Alignment.CenterHorizontally) {
                        Text("${left / 60000}", style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold)
                        Text("min left", style = MaterialTheme.typography.labelSmall)
                    }
                }
            }
            val why = task?.why?.ifBlank { null } ?: b.why.ifBlank { null }
            why?.let {
                Surface(color = MaterialTheme.colorScheme.secondaryContainer, shape = RoundedCornerShape(12.dp)) {
                    Text("Why this matters: $it", Modifier.padding(12.dp), style = MaterialTheme.typography.bodyMedium)
                }
            }
            task?.checklist?.takeIf { it.isNotEmpty() }?.let { items ->
                Text("Subtasks", style = MaterialTheme.typography.labelLarge)
                items.forEach { c ->
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Checkbox(c.done, onCheckedChange = null)
                        Text(c.title, Modifier.padding(start = 8.dp))
                    }
                }
            }
            val lessons = snap.practiceFor(b)
            if (lessons.isNotEmpty()) {
                Text("Working on", style = MaterialTheme.typography.labelLarge)
                lessons.forEach { l -> LessonRow(l) { note -> act("Note saved") { repo.comment(l.id, note) } } }
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if (b.status == "planned") Button(onClick = { act("Started") { repo.start(b) } }, Modifier.weight(1f).height(48.dp)) {
                    Icon(Icons.Filled.PlayArrow, null); Spacer(Modifier.width(6.dp)); Text("Start")
                }
                if (b.status == "active" && b.task_id != null) OutlinedButton(onClick = { sheet = "pause" }, Modifier.weight(1f).height(48.dp)) { Text("Pause") }
                if (b.task_id != null) FilledTonalButton(onClick = { sheet = "done" }, Modifier.weight(1f).height(48.dp)) {
                    Icon(Icons.Filled.Check, null); Spacer(Modifier.width(6.dp)); Text("Complete")
                }
            }
            val planned = ((ms(b.end_at) - ms(b.start_at)) / 60000).toInt()
            EarnedPop(app.tempus.rewards.RewardRules.earned(((System.currentTimeMillis() - (snap.startedAt[b.id] ?: ms(b.start_at))) / 60000).toInt(), planned), celebrate)
            if (b.task_id != null) TextButton(onClick = { open(b.task_id) }) {
                val n = snap.thread(b.task_id).size
                Text(if (n > 0) "Open task · $n messages with Tempus" else "Open task · talk to Tempus about it")
            }
        }
    }
    when (sheet) {
        "pause" -> ChoiceSheet("Why are you pausing?", "Honest reasons help Tempus plan better. Pausing earns no unlock time.",
            listOf("lost_focus", "sleepy", "urgent_work", "blocked"), { sheet = null }) { r ->
            sheet = null; act("Paused") { repo.pause(b, r, "later", "", snap.startedAt[b.id]) }
        }
        "done" -> ChoiceSheet("How did it go?", "Finishing at least half the block earns unlock minutes.",
            listOf("balanced", "easy", "hard", "unexpected"), { sheet = null }) { d ->
            sheet = null; celebrate++
            act("Done, nice work") { repo.complete(b, d, finished = true, startedAt = snap.startedAt[b.id]) }
        }
    }
}

@Composable
private fun LessonRow(lesson: RTask, onNote: (String) -> Unit) {
    var open by remember { mutableStateOf(false) }
    var note by remember { mutableStateOf("") }
    Surface(shape = RoundedCornerShape(12.dp), tonalElevation = 2.dp, modifier = Modifier.fillMaxWidth().animateContentSize()) {
        Column(Modifier.clickable { open = !open }.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Icon(Icons.Filled.Star, null, tint = GoalColor, modifier = Modifier.size(18.dp))
                Text(lesson.title, Modifier.padding(start = 8.dp).weight(1f), fontWeight = FontWeight.Medium)
                lesson.deadline?.let { Text("by ${it.take(10)}", style = MaterialTheme.typography.labelSmall) }
            }
            lesson.notes.lines().lastOrNull { it.isNotBlank() }?.let { if (!open) EmptyHint(it) }
            if (open) {
                OutlinedTextField(note, { note = it }, placeholder = { Text("How did it go?") }, modifier = Modifier.fillMaxWidth())
                TextButton(enabled = note.isNotBlank(), onClick = { onNote(note); note = ""; open = false }) { Text("Save note") }
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
private fun ChoiceSheet(title: String, hint: String, options: List<String>, onDismiss: () -> Unit, onPick: (String) -> Unit) {
    ModalBottomSheet(onDismissRequest = onDismiss) {
        Column(Modifier.padding(horizontal = 24.dp).padding(bottom = 32.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Text(title, style = MaterialTheme.typography.titleLarge)
            EmptyHint(hint)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                options.forEach { o -> FilterChip(selected = false, onClick = { onPick(o) }, label = { Text(label(o)) }) }
            }
        }
    }
}

@Composable
private fun RewardCard(repo: Repository, snap: Snapshot, now: Long, act: (String, suspend () -> Unit) -> Unit) {
    val policy = remember { FocusPolicy(repo.settings) }
    val unlockedFor = ((repo.settings.unlockUntil - now) / 60000).coerceAtLeast(0)
    val focus = policy.focusNow()
    Card(Modifier.fillMaxWidth(), colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.primaryContainer)) {
        Column(Modifier.padding(20.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Row(verticalAlignment = Alignment.Bottom) {
                val shown by animateIntAsState(snap.balance, tween(if (reducedMotion()) 0 else 900), label = "balance")
                Text("$shown", style = MaterialTheme.typography.displaySmall, fontWeight = FontWeight.Bold)
                Text(" min earned", Modifier.padding(bottom = 6.dp), style = MaterialTheme.typography.titleSmall)
                Spacer(Modifier.weight(1f))
                Icon(if (unlockedFor > 0) Icons.Filled.Done else Icons.Filled.Lock, null)
            }
            Text(
                when {
                    focus != null -> "Focus on “$focus”. Unlocking opens after the block."
                    unlockedFor > 0 -> "Distractions unlocked for $unlockedFor more min."
                    else -> "Distractions are locked. Finish blocks to earn time."
                },
                style = MaterialTheme.typography.bodyMedium,
            )
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                listOf(5, 15, 30).forEach { m ->
                    FilledTonalButton(enabled = focus == null && snap.balance >= m, onClick = { act("Unlocked for $m min") { repo.spend(m, "Unlocked from phone") } },
                        modifier = Modifier.weight(1f)) { Text("$m min") }
                }
            }
        }
    }
}

@Composable
private fun TimelineRow(b: RBlock, snap: Snapshot, onOpen: () -> Unit) {
    val color = areaColor(b.area)
    val lessons = snap.practiceFor(b)
    Row(Modifier.fillMaxWidth().height(IntrinsicSize.Min).clip(RoundedCornerShape(8.dp)).clickable(enabled = b.task_id != null || b.goal_slug != null, onClick = onOpen),
        verticalAlignment = Alignment.CenterVertically) {
        Text(hm(b.start_at), Modifier.width(52.dp), style = MaterialTheme.typography.labelLarge)
        Box(Modifier.width(4.dp).fillMaxHeight().clip(RoundedCornerShape(2.dp)).background(color))
        Column(Modifier.padding(start = 12.dp, top = 6.dp, bottom = 6.dp)) {
            Text(b.title, fontWeight = FontWeight.Medium)
            val minutes = (ms(b.end_at) - ms(b.start_at)) / 60000
            EmptyHint(buildString {
                append("$minutes min")
                if (b.kind == "goal") append(" · goal slot")
                b.tier?.let { append(" · Tier $it") }
                if (lessons.isNotEmpty()) append(" · ${lessons.joinToString { it.title }}")
            })
        }
    }
}

// ------------------------------------------------------------------------------------ Plans
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Plans(repo: Repository, snap: Snapshot, act: (String, suspend () -> Unit) -> Unit, open: (Long?) -> Unit) {
    val tasks = snap.openTasks()
    val goals = snap.goals.filter { it.kind == "habit" }
    if (goals.isNotEmpty()) {
        SectionTitle("Long-term goals", "${goals.size}")
        goals.forEach { g ->
            Card(Modifier.fillMaxWidth().clickable { UiRequests.goal.value = g.slug }, shape = RoundedCornerShape(20.dp),
                colors = CardDefaults.cardColors(containerColor = androidx.compose.ui.graphics.lerp(MaterialTheme.colorScheme.surface, areaColor(g.area), 0.08f))) {
                Row(Modifier.padding(14.dp), verticalAlignment = Alignment.CenterVertically) {
                    Box(Modifier.size(10.dp).clip(CircleShape).background(GoalColor))
                    Column(Modifier.padding(start = 12.dp).weight(1f)) {
                        Text(g.title, fontWeight = FontWeight.SemiBold)
                        EmptyHint(g.slot?.let { "${it.days_text} · ${it.start} · ${it.minutes} min" } ?: "No slot yet")
                    }
                    if (g.status == "paused") Text("paused", style = MaterialTheme.typography.labelSmall)
                }
            }
        }
    }
    SectionTitle("Your tasks", if (tasks.isEmpty()) null else "${tasks.size}")
    if (tasks.isEmpty()) EmptyHint("Nothing open. Tell Tempus in Chat what you want to do.")
    // Tiles, two per row: area colour, cover strip, progress and the next block. Tap = the task's page.
    tasks.take(16).chunked(2).forEach { row ->
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            row.forEach { t -> TaskTile(t, snap, Modifier.weight(1f)) { open(t.id) } }
            if (row.size == 1) Spacer(Modifier.weight(1f))
        }
    }
    val done = snap.tasks.values.filter { it.status == "done" && !it.practice }
    if (done.isNotEmpty()) {
        SectionTitle("Done", "${done.size}")
        done.take(6).forEach { t ->
            Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp)).clickable { open(t.id) }.padding(8.dp),
                verticalAlignment = Alignment.CenterVertically) {
                Icon(Icons.Filled.CheckCircle, null, tint = areaColor(t.area), modifier = Modifier.size(18.dp))
                Text(t.title, Modifier.padding(start = 8.dp), color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
    }

    SectionTitle("Waiting for you", if (snap.strategies.isEmpty()) null else "${snap.strategies.size}")
    if (snap.strategies.isEmpty()) EmptyHint("No plans need an answer.")
    snap.strategies.forEach { st -> StrategyCard(repo, st, act) }

    SectionTitle("Free time")
    if (snap.freeTime.isEmpty()) EmptyHint("No unplanned gaps in your hours.")
    snap.freeTime.take(3).forEach { g ->
        Card(Modifier.fillMaxWidth()) {
            Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("${hm(g.start_at)} – ${hm(g.end_at)} is free (${g.minutes} min)", fontWeight = FontWeight.Medium)
                EmptyHint("Want to use it?")
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    g.suggestions.forEach { s ->
                        SuggestionChip(onClick = { act("Added to your plan") { repo.acceptFreeTime(g, s) } },
                            label = { Text("${s.title} · ${minOf(s.minutes, g.minutes)}m") })
                    }
                }
            }
        }
    }

    var title by remember { mutableStateOf("") }
    var minutes by remember { mutableStateOf("30") }
    var plan by remember { mutableStateOf("") }
    SectionTitle("Quick add")
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedTextField(title, { title = it }, label = { Text("Task") }, singleLine = true, modifier = Modifier.fillMaxWidth())
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                listOf("15", "30", "60").forEach { m -> FilterChip(minutes == m, { minutes = m }, label = { Text("$m min") }) }
            }
            Button(enabled = title.isNotBlank(), onClick = { val t = title; act("Task queued") { repo.addTask(t, minutes.toInt(), "") }; title = "" }) {
                Icon(Icons.Filled.Add, null); Spacer(Modifier.width(6.dp)); Text("Add task")
            }
        }
    }
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("Send a plan", fontWeight = FontWeight.Medium)
            EmptyHint("Paste notes or a plan from anywhere; your PC breaks it down and asks before scheduling.")
            OutlinedTextField(plan, { plan = it }, modifier = Modifier.fillMaxWidth().heightIn(min = 100.dp))
            Button(enabled = plan.isNotBlank(), onClick = { val p = plan; act("Plan sent") { repo.submitPlan(p) }; plan = "" }) { Text("Send to Tempus") }
        }
    }
}

@Composable
private fun StrategyCard(repo: Repository, st: RStrategy, act: (String, suspend () -> Unit) -> Unit) {
    ElevatedCard(Modifier.fillMaxWidth().animateContentSize()) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text(st.title, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
            when (st.status) {
                "negotiating" -> {
                    // One question at a time, like the PC chat.
                    val qs = st.questions.orEmpty()
                    var i by remember(st.id) { mutableIntStateOf(0) }
                    val answers = remember(st.id) { mutableStateMapOf<String, String>().apply { qs.forEach { put(it.key, it.default ?: it.choices?.firstOrNull() ?: "") } } }
                    if (qs.isNotEmpty()) {
                        val q = qs[i]
                        LinearProgressIndicator(progress = { (i + 1f) / qs.size }, Modifier.fillMaxWidth())
                        Text(q.question, fontWeight = FontWeight.Medium)
                        val choices = q.choices?.filter { it.isNotBlank() }.orEmpty()
                        if (choices.isNotEmpty()) choices.forEach { c ->
                            Row(Modifier.fillMaxWidth().clickable { answers[q.key] = c }, verticalAlignment = Alignment.CenterVertically) {
                                RadioButton(answers[q.key] == c, { answers[q.key] = c }); Text(label(c))
                            }
                        } else OutlinedTextField(answers[q.key] ?: "", { answers[q.key] = it }, modifier = Modifier.fillMaxWidth())
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            if (i > 0) TextButton(onClick = { i-- }) { Text("Back") }
                            Spacer(Modifier.weight(1f))
                            if (i < qs.size - 1) Button(onClick = { i++ }) { Text("Next") }
                            else Button(onClick = { act("Answers sent; your PC will price the options") { repo.answer(st.id, answers.toMap()) } }) { Text("Send") }
                        }
                    }
                }
                "awaiting_confirmation" -> {
                    var pick by remember(st.id) { mutableStateOf(st.options?.firstOrNull { it.recommended }?.key) }
                    st.options?.forEach { o ->
                        val selected = pick == o.key
                        OutlinedCard(
                            onClick = { pick = o.key }, Modifier.fillMaxWidth(),
                            border = CardDefaults.outlinedCardBorder().let { if (selected) androidx.compose.foundation.BorderStroke(2.dp, MaterialTheme.colorScheme.primary) else it },
                        ) {
                            Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                                Row(verticalAlignment = Alignment.CenterVertically) {
                                    RadioButton(selected, { pick = o.key })
                                    Text(o.label, fontWeight = FontWeight.Medium, modifier = Modifier.weight(1f))
                                    if (o.recommended) Badge(containerColor = Tier3, contentColor = Color.White) { Text("recommended") }
                                }
                                if (o.tradeoff.isNotBlank()) EmptyHint(o.tradeoff)
                                o.preview?.take(3)?.forEach { p -> Text("${hm(p.start_at)}  ${p.title}", style = MaterialTheme.typography.bodySmall) }
                            }
                        }
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        TextButton(onClick = { act("Plan rejected") { repo.confirm(st.id, null) } }) { Text("Reject") }
                        Spacer(Modifier.weight(1f))
                        Button(enabled = pick != null, onClick = { act("Locked in") { repo.confirm(st.id, pick) } }) { Text("Lock ${pick ?: ""}") }
                    }
                }
                else -> EmptyHint("Your PC will draft questions on its next sync.")
            }
        }
    }
}

// ------------------------------------------------------------------------------------ Settings
@Composable
private fun SettingsScreen(repo: Repository, snap: Snapshot, onSignOut: () -> Unit) {
    val ctx = LocalContext.current
    val s = repo.settings
    var lock by remember { mutableStateOf(s.lockUnlessEarned) }
    SectionTitle("Blocking")
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            SettingRow("Focus blocker", "Accessibility: blocks apps + Reels/Shorts during focus", "Open") {
                ctx.startActivity(Intent(SysSettings.ACTION_ACCESSIBILITY_SETTINGS))
            }
            SettingRow("Usage access", if (Usage.allowed(ctx)) "Allowed" else "Needed for today's screen time", "Open") {
                ctx.startActivity(Intent(SysSettings.ACTION_USAGE_ACCESS_SETTINGS))
            }
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text("Locked unless earned", fontWeight = FontWeight.Medium)
                    EmptyHint(if (lock) "Distractions stay locked until you spend earned minutes" else "Only blocked during focus blocks")
                }
                Switch(lock, { lock = it; s.lockUnlessEarned = it })
            }
        }
    }
    var chosen by remember { mutableStateOf(s.distracting) }
    var showApps by remember { mutableStateOf(false) }
    SectionTitle("Distracting apps", "${chosen.size} selected")
    val pm = ctx.packageManager
    val apps = remember {
        pm.queryIntentActivities(Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER), 0)
            .map { it.activityInfo.packageName to it.loadLabel(pm).toString() }.distinctBy { it.first }
            .filter { it.first != ctx.packageName }.sortedWith(compareBy({ it.first !in s.distracting }, { it.second.lowercase() }))
    }
    Card(Modifier.fillMaxWidth().animateContentSize()) {
        Column(Modifier.padding(vertical = 8.dp)) {
            (if (showApps) apps else apps.take(6)).forEach { (pkg, name) ->
                Row(Modifier.fillMaxWidth().clickable {
                    chosen = if (pkg in chosen) chosen - pkg else chosen + pkg; s.distracting = chosen
                }.padding(horizontal = 16.dp, vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                    Text(name, Modifier.weight(1f))
                    Checkbox(pkg in chosen, null)
                }
            }
            TextButton(onClick = { showApps = !showApps }, Modifier.padding(horizontal = 8.dp)) { Text(if (showApps) "Show fewer" else "Show all ${apps.size} apps") }
        }
    }
    val usage = remember { Usage.today(ctx) }
    SectionTitle("Today on this phone")
    if (usage.isEmpty()) EmptyHint("Allow usage access to see it.")
    val max = usage.maxOfOrNull { it.second }?.coerceAtLeast(1) ?: 1
    usage.forEach { (name, m) ->
        Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Row { Text(name, Modifier.weight(1f)); Text("$m min", style = MaterialTheme.typography.labelLarge) }
            LinearProgressIndicator(progress = { m.toFloat() / max }, Modifier.fillMaxWidth().height(6.dp).clip(RoundedCornerShape(3.dp)))
        }
    }
    SectionTitle("Account")
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(s.email ?: "", fontWeight = FontWeight.Medium)
            EmptyHint("Last sync: ${if (s.lastSync == 0L) "never" else HM.format(Instant.ofEpochMilli(s.lastSync))} · ${snap.pendingOps} queued")
            OutlinedButton(onClick = onSignOut) { Text("Sign out") }
        }
    }
}

@Composable
private fun SettingRow(title: String, subtitle: String, action: String, onClick: () -> Unit) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) { Text(title, fontWeight = FontWeight.Medium); EmptyHint(subtitle) }
        FilledTonalButton(onClick = onClick) { Text(action) }
    }
}


@Composable
private fun QuickAdd(onDismiss: () -> Unit, onSend: (String) -> Unit) {
    var text by remember { mutableStateOf("") }
    AlertDialog(onDismissRequest = onDismiss, title = { Text("Quick add") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("Say it however you like. Tempus reviews it and asks only what it needs.",
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                OutlinedTextField(text, { text = it }, placeholder = { Text("e.g. renew passport this week") }, modifier = Modifier.fillMaxWidth())
            }
        },
        confirmButton = { Button(enabled = text.isNotBlank(), onClick = { onSend(text.trim()) }) { Text("Add") } },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel") } })
}

/** Ask for the notification permission with a reason, once, instead of a cold system prompt. */
@Composable
private fun NotificationOptIn() {
    val ctx = LocalContext.current
    if (android.os.Build.VERSION.SDK_INT < 33) return
    val prefs = remember { ctx.getSharedPreferences("tempus", android.content.Context.MODE_PRIVATE) }
    var hidden by remember { mutableStateOf(prefs.getBoolean("notif_optin_done", false) || app.tempus.live.LiveBlock.allowed(ctx)) }
    val ask = androidx.activity.compose.rememberLauncherForActivityResult(
        androidx.activity.result.contract.ActivityResultContracts.RequestPermission()) {
        prefs.edit().putBoolean("notif_optin_done", true).apply(); hidden = true
    }
    if (hidden) return
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("Keep your current block in the notification bar?", fontWeight = FontWeight.Medium)
            EmptyHint("A quiet countdown with Done, Pause and +10 min, so you never need to open the app mid-block.")
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(onClick = { ask.launch(android.Manifest.permission.POST_NOTIFICATIONS) }) { Text("Turn on") }
                TextButton(onClick = { prefs.edit().putBoolean("notif_optin_done", true).apply(); hidden = true }) { Text("Not now") }
            }
        }
    }
}


@Composable
private fun TaskTile(t: RTask, snap: Snapshot, modifier: Modifier, onClick: () -> Unit) {
    val c = areaColor(t.area)
    val steps = t.checklist
    val pct = if (steps.isNotEmpty()) steps.count { it.done }.toFloat() / steps.size
        else if (t.estimate_min > 0) (t.estimate_min - t.remaining_min).toFloat() / t.estimate_min else 0f
    val next = snap.blocks.firstOrNull { it.task_id == t.id && it.status in setOf("planned", "active") }
    Card(modifier.clickable(onClick = onClick), shape = RoundedCornerShape(22.dp),
        colors = CardDefaults.cardColors(containerColor = androidx.compose.ui.graphics.lerp(MaterialTheme.colorScheme.surface, c, 0.08f))) {
        Cover(t.title, t.area, 44.dp, Modifier.clip(RoundedCornerShape(topStart = 22.dp, topEnd = 22.dp)))
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(Areas.labels[t.area] ?: "Other", color = c, style = MaterialTheme.typography.labelSmall)
            Text(t.title, fontWeight = FontWeight.SemiBold, maxLines = 2, style = MaterialTheme.typography.bodyMedium)
            LinearProgressIndicator(progress = { pct }, Modifier.fillMaxWidth().height(5.dp).clip(RoundedCornerShape(3.dp)),
                color = c, trackColor = c.copy(alpha = 0.15f))
            Text(if (steps.isNotEmpty()) "${steps.count { it.done }}/${steps.size} steps" else "${t.remaining_min} min left",
                style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Text(next?.let { "▶ ${hm(it.start_at)}" } ?: "No slot yet", style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}
