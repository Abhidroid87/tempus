package app.tempus.ui

import android.app.TimePickerDialog
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.Send
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import app.tempus.data.ChangeSet
import app.tempus.data.Repository
import app.tempus.data.Snapshot
import app.tempus.data.ms
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter

private val DAY_KEYS = listOf("mon", "tue", "wed", "thu", "fri", "sat", "sun")
private val WHEN = DateTimeFormatter.ofPattern("EEE h:mm a").withZone(ZoneId.systemDefault())

/**
 * A long-term goal on the phone: its slot (time, length, days; pause), the next sessions, the lessons
 * inside it, and a chat about this goal only. Slot edits you make here apply directly; the AI's
 * suggestions come back as changes to Apply.
 */
@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
fun GoalScreen(repo: Repository, snap: Snapshot, slug: String, snackbar: SnackbarHostState,
               act: (String, suspend () -> Unit) -> Unit, onBack: () -> Unit, openTask: (Long) -> Unit) {
    val g = snap.goals.firstOrNull { it.slug == slug }
    val ctx = LocalContext.current
    var text by remember { mutableStateOf("") }
    Scaffold(
        topBar = { TopAppBar(title = { Text(g?.title ?: "Goal", maxLines = 1) },
            navigationIcon = { IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Back") } }) },
        snackbarHost = { SnackbarHost(snackbar) },
        bottomBar = {
            Surface(tonalElevation = 3.dp) {
                Row(Modifier.fillMaxWidth().navigationBarsPadding().imePadding().padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
                    MicButton(prompt = "About this goal") { text = it }
                    OutlinedTextField(text, { text = it }, Modifier.weight(1f), maxLines = 4, shape = RoundedCornerShape(18.dp),
                        placeholder = { Text("About this goal only…") })
                    IconButton(enabled = text.isNotBlank(), onClick = { val b = text.trim(); text = ""
                        act("Sent; Tempus answers on the next sync") { repo.goalComment(slug, b) } }) { Icon(Icons.AutoMirrored.Filled.Send, "Send") }
                }
            }
        },
    ) { pad ->
        if (g == null) { Box(Modifier.padding(pad).fillMaxSize(), contentAlignment = Alignment.Center) { Text("Sync to see this goal.") }; return@Scaffold }
        val sl = g.slot
        var start by remember(sl) { mutableStateOf(sl?.start ?: "18:30") }
        var minutes by remember(sl) { mutableIntStateOf(sl?.minutes ?: 30) }
        var days by remember(sl) { mutableStateOf(sl?.days?.toSet() ?: DAY_KEYS.toSet()) }
        val dirty = start != sl?.start || minutes != sl?.minutes || days != sl?.days?.toSet()
        val upcoming = snap.blocks.filter { it.goal_slug == slug && it.kind == "goal" && it.status in setOf("planned", "active") }.take(4)
        val lessons = snap.tasks.values.filter { it.practice && it.goal_slug == slug && it.status !in setOf("done", "dropped") }
        LazyColumn(Modifier.padding(pad).fillMaxSize(), contentPadding = PaddingValues(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            item {
                Box {
                    Cover(g.title, g.area, 120.dp)
                    Text("LONG-TERM GOAL" + if (g.status == "paused") " · PAUSED" else "", Modifier.align(Alignment.BottomStart).padding(14.dp),
                        style = MaterialTheme.typography.labelMedium, color = GoalColor)
                }
            }
            if (g.why.isNotBlank()) item { Text("Why: ${g.why}") }
            item {
                OutlinedCard(Modifier.fillMaxWidth()) {
                    Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                        Text("Your slot", fontWeight = FontWeight.SemiBold)
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                            AssistChip(onClick = {
                                val (h, m) = start.split(":").map { it.toInt() }
                                TimePickerDialog(ctx, { _, hh, mm -> start = "%02d:%02d".format(hh, mm) }, h, m,
                                    false).show()
                            }, label = { Text("Starts $start") })
                            listOf(15, 30, 45, 60).forEach { v -> FilterChip(minutes == v, { minutes = v }, label = { Text("${v}m") }) }
                        }
                        FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                            DAY_KEYS.forEach { d -> FilterChip(d in days, { days = if (d in days) days - d else days + d },
                                label = { Text(d.take(2).replaceFirstChar { it.uppercase() }) }) }
                        }
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            Button(enabled = dirty && days.isNotEmpty(), onClick = {
                                act("Saved; your PC replans") { repo.goalUpdate(slug, start, minutes, DAY_KEYS.filter { it in days }, null) }
                            }) { Text("Save slot") }
                            TextButton(onClick = {
                                act(if (g.status == "paused") "Resumed" else "Paused") {
                                    repo.goalUpdate(slug, null, null, null, if (g.status == "paused") "active" else "paused")
                                }
                            }) { Text(if (g.status == "paused") "Resume goal" else "Pause goal") }
                        }
                    }
                }
            }
            if (upcoming.isNotEmpty()) item {
                Text("Next sessions", style = MaterialTheme.typography.titleSmall)
                upcoming.forEach { b -> Text("${WHEN.format(Instant.ofEpochMilli(ms(b.start_at)))} · ${(ms(b.end_at) - ms(b.start_at)) / 60000} min",
                    style = MaterialTheme.typography.bodyMedium) }
            }
            if (lessons.isNotEmpty()) item {
                Text("Working on", style = MaterialTheme.typography.titleSmall)
                lessons.forEach { l -> TextButton(onClick = { openTask(l.id) }) { Text("★ ${l.title}") } }
            }
            item { Text("Conversation", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold) }
            val thread = snap.goalThread(slug)
            if (thread.isEmpty()) item {
                Text("Ask anything about this goal: “move it to 6 am on weekdays”, “what should I practise next?”",
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            items(thread, key = { it.id }) { c ->
                val mine = c.source != "ai"
                Row(Modifier.fillMaxWidth(), horizontalArrangement = if (mine) Arrangement.End else Arrangement.Start) {
                    Column(Modifier.widthIn(max = 320.dp).background(if (mine) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.surfaceVariant,
                        RoundedCornerShape(18.dp)).padding(horizontal = 14.dp, vertical = 10.dp)) {
                        Text(c.body, color = if (mine) MaterialTheme.colorScheme.onPrimary else MaterialTheme.colorScheme.onSurfaceVariant)
                        if (c.id.startsWith("local-")) Text("waiting for your PC…", style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.onPrimary.copy(alpha = 0.7f))
                        c.change_set?.let { cs -> if (!mine) GoalChanges(cs, onTalk = { text = it }) { rows, discard ->
                            act(if (discard) "Discarded" else "Applying on your PC's next sync") { repo.goalApply(slug, c.id, rows, discard) } } }
                    }
                }
            }
        }
    }
}

@Composable
private fun GoalChanges(cs: ChangeSet, onTalk: (String) -> Unit, onApply: (List<String>?, Boolean) -> Unit) {
    val picked = remember(cs) { mutableStateListOf<String>().apply { addAll(cs.rows.map { it.id }) } }
    val open = cs.status == "proposed"
    OutlinedCard(Modifier.fillMaxWidth().padding(top = 8.dp)) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(if (open) "PROPOSED CHANGES" else if (cs.status == "revised") "REPLACED BY A NEWER PROPOSAL" else cs.status.uppercase(), style = MaterialTheme.typography.labelSmall)
            cs.rows.forEach { r -> Row(verticalAlignment = Alignment.CenterVertically) {
                Checkbox(if (open) r.id in picked else cs.status == "applied", { on -> if (on) picked.add(r.id) else picked.remove(r.id) }, enabled = open)
                Text(r.label, style = MaterialTheme.typography.bodyMedium)
            } }
            if (open) Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(enabled = picked.isNotEmpty(), onClick = { onApply(picked.toList(), false) }) { Text("Apply") }
                TextButton(onClick = { onApply(null, true) }) { Text("Discard") }
            }
            if (open) TalkMoreRow(onTalk)
        }
    }
}
