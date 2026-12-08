package app.tempus.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.Send
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import app.tempus.data.ChangeSet
import app.tempus.data.RComment
import app.tempus.data.RTask
import app.tempus.data.Repository
import app.tempus.data.Snapshot
import app.tempus.data.ms
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter

private val WHEN = DateTimeFormatter.ofPattern("EEE HH:mm").withZone(ZoneId.systemDefault())

/**
 * One task: what it is, its subtasks, what Tempus knows about it, and your conversation with the AI
 * about this task only. Messages queue offline; the PC's model answers on its next sync and can
 * change the task (later / drop / done / break it down), which shows up here and in "What Tempus did".
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun TaskScreen(
    repo: Repository, snap: Snapshot, taskId: Long, snackbar: SnackbarHostState,
    act: (String, suspend () -> Unit) -> Unit, onBack: () -> Unit,
) {
    val task = snap.tasks[taskId]
    val thread = snap.thread(taskId)
    var text by remember { mutableStateOf("") }
    val list = rememberLazyListState()
    LaunchedEffect(thread.size) { if (thread.isNotEmpty()) list.animateScrollToItem(thread.size + 1) }
    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text(task?.title ?: "Task", maxLines = 1) },
                navigationIcon = { IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Back") } },
            )
        },
        snackbarHost = { SnackbarHost(snackbar) },
        bottomBar = {
            Surface(tonalElevation = 3.dp) {
                Row(Modifier.fillMaxWidth().navigationBarsPadding().imePadding().padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
                    MicButton(prompt = "About this task") { text = it }
                    OutlinedTextField(
                        text, { text = it }, Modifier.weight(1f), maxLines = 4, shape = RoundedCornerShape(18.dp),
                        placeholder = { Text("About this task only: ask, add context, “not today”…") },
                    )
                    IconButton(enabled = text.isNotBlank() && task != null, onClick = {
                        val body = text.trim(); text = ""
                        act("Sent; Tempus answers on the next sync") { repo.comment(taskId, body) }
                    }) { Icon(Icons.AutoMirrored.Filled.Send, "Send") }
                }
            }
        },
    ) { pad ->
        if (task == null) {
            Box(Modifier.padding(pad).fillMaxSize(), contentAlignment = Alignment.Center) { Text("This task isn't on the phone yet. Sync and try again.") }
            return@Scaffold
        }
        LazyColumn(Modifier.padding(pad).fillMaxSize(), state = list, contentPadding = PaddingValues(16.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)) {
            item {
                Box {
                    Cover(task.title, task.area, 120.dp)
                    Surface(Modifier.align(Alignment.BottomStart).padding(12.dp), shape = RoundedCornerShape(99.dp),
                        color = MaterialTheme.colorScheme.surface.copy(alpha = 0.85f)) {
                        Text(Areas.labels[task.area] ?: "Other", Modifier.padding(horizontal = 10.dp, vertical = 4.dp),
                            color = areaColor(task.area), style = MaterialTheme.typography.labelLarge)
                    }
                }
            }
            item { TaskHeader(task, snap) }
            item {
                TimeSettingsCard(task) { nb, fixed, imp, rm, alarm ->
                    act(if (fixed) "Pinned; your PC moves the rest" else "Saved") { repo.updateTask(task.id, nb, fixed, imp, rm, alarm) }
                }
            }
            item {
                Text("Conversation", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold,
                    modifier = Modifier.padding(top = 8.dp))
                if (thread.isEmpty()) Text("Tell Tempus anything about this task: what “done” means, what blocks you, " +
                    "or ask it to break the task down. It keeps what it learns.",
                    style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            items(thread, key = { it.id }) { c ->
                Bubble(c, onApply = { rows, discard ->
                    act(if (discard) "Discarded" else "Applying on your PC's next sync") { repo.applyChanges(taskId, c.id, rows, discard) }
                }) { key -> act("Got it; your PC applies it on the next sync") { repo.chooseOption(taskId, c.id, key) } }
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun TaskHeader(t: RTask, snap: Snapshot) {
    val next = snap.blocks.firstOrNull { it.task_id == t.id && it.status in setOf("planned", "active") }
    ElevatedCard(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                AssistChip({}, { Text("Tier ${t.tier}") })
                AssistChip({}, { Text("${t.remaining_min} of ${t.estimate_min} min left") })
                t.deadline?.let { AssistChip({}, { Text("due ${it.take(10)}") }) }
                next?.let { AssistChip({}, { Text("next ${WHEN.format(Instant.ofEpochMilli(ms(it.start_at)))}") }) }
            }
            if (t.why.isNotBlank()) Text("Why: ${t.why}")
            if (t.checklist.isNotEmpty()) {
                Text("Subtasks", style = MaterialTheme.typography.labelLarge)
                t.checklist.forEach { c ->
                    Row(verticalAlignment = Alignment.CenterVertically) { Checkbox(c.done, null); Text(c.title, Modifier.padding(start = 8.dp)) }
                }
            }
            if (t.context.isNotEmpty()) {
                Text("What Tempus knows", style = MaterialTheme.typography.labelLarge)
                t.context.forEach { (k, v) -> Text("• ${k.replace('_', ' ')}: $v", style = MaterialTheme.typography.bodyMedium) }
            }
            if (t.notes.isNotBlank()) Text(t.notes, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

@Composable
private fun Bubble(c: RComment, onApply: (List<String>?, Boolean) -> Unit = { _, _ -> }, onOption: (String) -> Unit = {}) {
    val mine = c.source != "ai"
    val pending = c.intent == "pending"
    Row(Modifier.fillMaxWidth(), horizontalArrangement = if (mine) Arrangement.End else Arrangement.Start) {
        Column(
            Modifier.widthIn(max = 300.dp).background(
                if (mine) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.surfaceVariant,
                RoundedCornerShape(16.dp),
            ).padding(horizontal = 14.dp, vertical = 10.dp),
        ) {
            Text(c.body, color = if (mine) MaterialTheme.colorScheme.onPrimary else MaterialTheme.colorScheme.onSurfaceVariant)
            val meta = when {
                pending -> "waiting for your PC…"
                mine && c.intent != null && c.intent != "note" -> "${WHEN.format(Instant.ofEpochMilli(ms(c.created_at)))} · ${c.intent.replace('_', ' ')}"
                else -> WHEN.format(Instant.ofEpochMilli(ms(c.created_at)))
            }
            Text(meta, style = MaterialTheme.typography.labelSmall,
                color = (if (mine) MaterialTheme.colorScheme.onPrimary else MaterialTheme.colorScheme.onSurfaceVariant).copy(alpha = 0.7f))
            c.change_set?.let { if (!mine) ChangeSetCard(it, onApply) }
            val options = c.options.orEmpty()
            if (!mine && options.isNotEmpty()) {
                val picked = options.any { it.chosen }
                Column(Modifier.padding(top = 8.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    options.forEach { o ->
                        OutlinedCard(onClick = { onOption(o.key) }, enabled = !picked, modifier = Modifier.fillMaxWidth(),
                            colors = CardDefaults.outlinedCardColors(containerColor = if (o.chosen) MaterialTheme.colorScheme.primaryContainer else MaterialTheme.colorScheme.surface)) {
                            Column(Modifier.padding(10.dp)) {
                                Text((if (o.chosen) "✓ " else "") + o.label, fontWeight = FontWeight.Medium)
                                if (o.detail.isNotBlank()) Text(o.detail, style = MaterialTheme.typography.bodySmall)
                            }
                        }
                    }
                }
            }
        }
    }
}

/** What the AI did on its own (moved, added, learned) — notifications instead of a chat log. */
@Composable
fun ActivityFeed(snap: Snapshot, open: (Long?) -> Unit) {
    if (snap.activity.isEmpty()) return
    Text("What Tempus did", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(vertical = 4.dp)) {
            snap.activity.take(6).forEach { a ->
                ListItem(
                    headlineContent = { Text(a.summary, style = MaterialTheme.typography.bodyMedium) },
                    supportingContent = { Text(runCatching { WHEN.format(Instant.ofEpochMilli(ms(a.created_at))) }.getOrDefault("")) },
                    modifier = if (a.task_id != null) Modifier.clickable { open(a.task_id) } else Modifier,
                )
            }
        }
    }
}


/** The side bot's proposal for this task: untick what you don't want, see the effect, Apply. */
@Composable
private fun ChangeSetCard(cs: ChangeSet, onApply: (List<String>?, Boolean) -> Unit) {
    val picked = remember(cs) { mutableStateListOf<String>().apply { addAll(cs.rows.map { it.id }) } }
    val open = cs.status == "proposed"
    OutlinedCard(Modifier.fillMaxWidth().padding(top = 8.dp)) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(when (cs.status) { "proposed" -> "PROPOSED CHANGES"; "applied" -> "APPLIED"; else -> "DISCARDED" },
                style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            cs.rows.forEach { r ->
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Checkbox(checked = if (open) r.id in picked else cs.status == "applied", enabled = open,
                        onCheckedChange = { on -> if (on) picked.add(r.id) else picked.remove(r.id) })
                    Text(r.label, style = MaterialTheme.typography.bodyMedium)
                }
            }
            val before = cs.before.firstOrNull()?.let { WHEN.format(Instant.ofEpochMilli(ms(it.start_at))) }
            val after = cs.after.firstOrNull()?.let { WHEN.format(Instant.ofEpochMilli(ms(it.start_at))) }
            if (before != null || after != null) Text("${before ?: "no block"}  →  ${after ?: "off the plan"}",
                style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary)
            if (cs.consequence.isNotBlank()) Text(cs.consequence, style = MaterialTheme.typography.bodySmall)
            if (open) Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(enabled = picked.isNotEmpty(), onClick = { onApply(picked.toList(), false) }) { Text("Apply") }
                TextButton(onClick = { onApply(null, true) }) { Text("Discard") }
            }
        }
    }
}
