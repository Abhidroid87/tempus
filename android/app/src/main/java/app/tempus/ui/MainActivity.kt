package app.tempus.ui

import android.content.Intent
import android.os.Bundle
import android.provider.Settings as SysSettings
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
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

// Minimal, functional screens: the point of this build is the plumbing (sync, blocking, rewards).
class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val repo = Repository.get(this)
        setContent { MaterialTheme { Surface(Modifier.fillMaxSize()) { Root(repo) } } }
    }
}

@Composable
private fun Root(repo: Repository) {
    var signedIn by remember { mutableStateOf(repo.settings.configured && repo.settings.signedIn) }
    if (!signedIn) Login(repo) { signedIn = true } else Main(repo)
}

@Composable
private fun Login(repo: Repository, onDone: () -> Unit) {
    val s = repo.settings
    var url by remember { mutableStateOf(s.supabaseUrl) }
    var key by remember { mutableStateOf(s.anonKey) }
    var email by remember { mutableStateOf(s.email ?: "") }
    var pass by remember { mutableStateOf("") }
    var error by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    val ctx = androidx.compose.ui.platform.LocalContext.current
    Column(Modifier.padding(20.dp).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Text("Tempus", style = MaterialTheme.typography.headlineMedium)
        Text("Sign in with the phone login you made in Supabase (then run `tempus supabase owner <email>` on the PC).")
        OutlinedTextField(url, { url = it }, label = { Text("Supabase URL") }, modifier = Modifier.fillMaxWidth())
        OutlinedTextField(key, { key = it }, label = { Text("Anon / publishable key") }, modifier = Modifier.fillMaxWidth())
        OutlinedTextField(email, { email = it }, label = { Text("Email") }, modifier = Modifier.fillMaxWidth())
        OutlinedTextField(pass, { pass = it }, label = { Text("Password") }, visualTransformation = PasswordVisualTransformation(), modifier = Modifier.fillMaxWidth())
        error?.let { Text(it, color = MaterialTheme.colorScheme.error) }
        Button(onClick = {
            s.supabaseUrl = url; s.anonKey = key
            scope.launch {
                try { repo.signIn(email.trim(), pass); SyncWorker.now(ctx); onDone() } catch (e: Exception) { error = e.message }
            }
        }) { Text("Sign in") }
    }
}

@Composable
private fun Main(repo: Repository) {
    val snap by repo.snapshot.collectAsStateWithLifecycle(Snapshot())
    var tab by remember { mutableIntStateOf(0) }
    var now by remember { mutableLongStateOf(System.currentTimeMillis()) }
    val ctx = androidx.compose.ui.platform.LocalContext.current
    LaunchedEffect(Unit) { while (true) { now = System.currentTimeMillis(); delay(15_000) } }
    LaunchedEffect(snap) { repo.publishFocusWindows(snap) } // the blocker sees new blocks immediately
    val act: (suspend () -> Unit) -> Unit = { block -> kotlinx.coroutines.MainScope().launch { block(); SyncWorker.now(ctx) } }
    Scaffold(bottomBar = {
        NavigationBar {
            listOf("Today", "Plans", "Settings").forEachIndexed { i, t -> NavigationBarItem(tab == i, { tab = i }, icon = {}, label = { Text(t) }) }
        }
    }) { pad ->
        Column(Modifier.padding(pad).padding(16.dp).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            val pcLine = if (snap.pc.state == "online") "PC online" else "PC offline: your actions wait in the queue"
            Text("$pcLine · ${snap.pendingOps} pending · balance ${snap.balance} min", style = MaterialTheme.typography.labelMedium)
            when (tab) {
                0 -> Today(repo, snap, now, act)
                1 -> Plans(repo, snap, act)
                else -> SettingsScreen(repo, snap)
            }
        }
    }
}

@Composable
private fun Today(repo: Repository, snap: Snapshot, now: Long, act: (suspend () -> Unit) -> Unit) {
    val policy = remember { FocusPolicy(repo.settings) }
    val unlockedFor = ((repo.settings.unlockUntil - now) / 60000).coerceAtLeast(0)
    ElevatedCard(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text("Reward balance: ${snap.balance} min", fontWeight = FontWeight.Bold)
            Text(if (unlockedFor > 0) "Distractions unlocked for $unlockedFor more min" else "Distractions locked. Finish blocks to earn time.")
            val focus = policy.focusNow()
            if (focus != null) Text("In focus (“$focus”): unlocking waits until the block ends.")
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                listOf(5, 15, 30).forEach { m ->
                    OutlinedButton(enabled = focus == null && snap.balance >= m, onClick = { act { repo.spend(m, "Unlocked from phone") } }) { Text("Unlock $m") }
                }
            }
        }
    }
    val cur = snap.current(now)
    if (cur == null) Text("Nothing running right now.") else CurrentBlock(repo, snap, cur, now, act)
    Text("Upcoming today", fontWeight = FontWeight.Bold)
    snap.upcoming(now).take(8).forEach { b -> Text("${hm(b.start_at)}–${hm(b.end_at)}  ${b.title}${b.tier?.let { " · T$it" } ?: ""}") }
}

@Composable
private fun CurrentBlock(repo: Repository, snap: Snapshot, b: RBlock, now: Long, act: (suspend () -> Unit) -> Unit) {
    val task = b.task_id?.let { snap.tasks[it] }
    var dialog by remember { mutableStateOf<String?>(null) }
    ElevatedCard(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(if (b.status == "active") "IN PROGRESS" else "NOW", style = MaterialTheme.typography.labelSmall)
            Text(b.title, style = MaterialTheme.typography.titleLarge)
            Text("${hm(b.start_at)}–${hm(b.end_at)} · ${((ms(b.end_at) - now) / 60000).coerceAtLeast(0)} min left")
            val why = task?.why?.ifBlank { null } ?: b.why.ifBlank { null }
            why?.let { Text("Why this matters: $it") }
            task?.checklist?.forEach { c -> Text("${if (c.done) "☑" else "☐"} ${c.title}") }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if (b.status == "planned") Button(onClick = { act { repo.start(b) } }) { Text("Start") }
                if (b.status == "active" && b.task_id != null) OutlinedButton(onClick = { dialog = "pause" }) { Text("Pause") }
                if (b.task_id != null) Button(onClick = { dialog = "done" }) { Text("Complete") }
            }
        }
    }
    if (dialog == "pause") ChoiceDialog("Pause: honest reason?", listOf("lost_focus", "sleepy", "urgent_work", "blocked"), { dialog = null }) { r ->
        act { repo.pause(b, r, "later", "", snap.startedAt[b.id]) }; dialog = null
    }
    if (dialog == "done") ChoiceDialog("How did it go?", listOf("balanced", "easy", "hard", "unexpected"), { dialog = null }) { d ->
        act { repo.complete(b, d, finished = true, startedAt = snap.startedAt[b.id]) }; dialog = null
    }
}

@Composable
private fun ChoiceDialog(title: String, options: List<String>, onDismiss: () -> Unit, onPick: (String) -> Unit) {
    AlertDialog(onDismissRequest = onDismiss, title = { Text(title) }, confirmButton = {}, dismissButton = { TextButton(onDismiss) { Text("Cancel") } },
        text = { Column { options.forEach { o -> TextButton({ onPick(o) }) { Text(o.replace('_', ' ')) } } } })
}

@Composable
private fun Plans(repo: Repository, snap: Snapshot, act: (suspend () -> Unit) -> Unit) {
    Text("Plans waiting for you", fontWeight = FontWeight.Bold)
    if (snap.strategies.isEmpty()) Text("None.")
    snap.strategies.forEach { st ->
        ElevatedCard(Modifier.fillMaxWidth()) {
            Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text(st.title, fontWeight = FontWeight.Bold)
                Text(st.status.replace('_', ' '))
                when (st.status) {
                    "negotiating" -> {
                        val answers = remember(st.id) { mutableStateMapOf<String, String>().apply { st.questions?.forEach { put(it.key, it.default ?: it.choices?.firstOrNull() ?: "") } } }
                        st.questions?.forEach { q -> OutlinedTextField(answers[q.key] ?: "", { answers[q.key] = it }, label = { Text(q.question) }, modifier = Modifier.fillMaxWidth()) }
                        Button(onClick = { act { repo.answer(st.id, answers.toMap()) } }) { Text("Send answers (PC prices the options)") }
                    }
                    "awaiting_confirmation" -> {
                        st.options?.forEach { o ->
                            Text("Option ${o.key}: ${o.label}${if (o.recommended) " · recommended" else ""}", fontWeight = FontWeight.SemiBold)
                            Text(o.tradeoff)
                            o.preview?.take(4)?.forEach { p -> Text("  ${hm(p.start_at)} ${p.title}") }
                            OutlinedButton(onClick = { act { repo.confirm(st.id, o.key) } }) { Text("Lock ${o.key}") }
                        }
                        TextButton(onClick = { act { repo.confirm(st.id, null) } }) { Text("Reject") }
                    }
                    else -> Text("The PC will draft questions on its next sync.")
                }
            }
        }
    }
    Text("Free time", fontWeight = FontWeight.Bold)
    if (snap.freeTime.isEmpty()) Text("No unplanned gaps in your hours.")
    snap.freeTime.take(3).forEach { g ->
        Text("Free ${hm(g.start_at)}–${hm(g.end_at)} (${g.minutes} min)")
        g.suggestions.forEach { s -> OutlinedButton(onClick = { act { repo.acceptFreeTime(g, s) } }) { Text("${s.title} · ${minOf(s.minutes, g.minutes)}m") } }
    }
    var title by remember { mutableStateOf("") }
    var minutes by remember { mutableStateOf("30") }
    var plan by remember { mutableStateOf("") }
    Text("Add a task", fontWeight = FontWeight.Bold)
    OutlinedTextField(title, { title = it }, label = { Text("Task") }, modifier = Modifier.fillMaxWidth())
    OutlinedTextField(minutes, { minutes = it }, label = { Text("Minutes") })
    Button(enabled = title.isNotBlank(), onClick = { act { repo.addTask(title, minutes.toIntOrNull() ?: 30, "") }; title = "" }) { Text("Queue task") }
    Text("Submit a plan (from another AI, notes…)", fontWeight = FontWeight.Bold)
    OutlinedTextField(plan, { plan = it }, label = { Text("Plan text") }, modifier = Modifier.fillMaxWidth().heightIn(min = 100.dp))
    Button(enabled = plan.isNotBlank(), onClick = { act { repo.submitPlan(plan) }; plan = "" }) { Text("Send to Tempus") }
}

@Composable
private fun SettingsScreen(repo: Repository, snap: Snapshot) {
    val ctx = androidx.compose.ui.platform.LocalContext.current
    val s = repo.settings
    var lock by remember { mutableStateOf(s.lockUnlessEarned) }
    Text("Permissions", fontWeight = FontWeight.Bold)
    Button(onClick = { ctx.startActivity(Intent(SysSettings.ACTION_ACCESSIBILITY_SETTINGS)) }) { Text("Enable Tempus blocker (Accessibility)") }
    Button(onClick = { ctx.startActivity(Intent(SysSettings.ACTION_USAGE_ACCESS_SETTINGS)) }) { Text("Allow usage access") }
    Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
        Switch(lock, { lock = it; s.lockUnlessEarned = it })
        Spacer(Modifier.width(8.dp))
        Text(if (lock) "Distractions locked unless earned" else "Distractions blocked only during focus")
    }
    Text("Distracting apps (${s.distracting.size})", fontWeight = FontWeight.Bold)
    val pm = ctx.packageManager
    val apps = remember {
        pm.queryIntentActivities(Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER), 0)
            .map { it.activityInfo.packageName to it.loadLabel(pm).toString() }.distinctBy { it.first }.sortedBy { it.second.lowercase() }
    }
    var chosen by remember { mutableStateOf(s.distracting) }
    apps.filter { it.first != ctx.packageName }.forEach { (pkg, label) ->
        Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
            Checkbox(pkg in chosen, { on -> chosen = if (on) chosen + pkg else chosen - pkg; s.distracting = chosen })
            Text(label)
        }
    }
    Text("Today on this phone", fontWeight = FontWeight.Bold)
    val usage = remember { Usage.today(ctx) }
    if (usage.isEmpty()) Text("Allow usage access to see it.")
    usage.forEach { (label, m) -> Text("$label · $m min") }
    Text("Last sync: ${if (s.lastSync == 0L) "never" else HM.format(Instant.ofEpochMilli(s.lastSync))} · ${snap.pendingOps} queued")
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Button(onClick = { SyncWorker.now(ctx) }) { Text("Sync now") }
        OutlinedButton(onClick = { s.signOut() }) { Text("Sign out") }
    }
}
