package app.tempus.ui

import androidx.compose.runtime.saveable.rememberSaveable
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
import androidx.compose.ui.unit.sp
import androidx.compose.ui.graphics.Color
import app.tempus.data.ChangeSet
import app.tempus.data.RComment
import app.tempus.data.RTask
import app.tempus.data.Repository
import app.tempus.data.Snapshot
import app.tempus.data.ms
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter

private val WHEN = DateTimeFormatter.ofPattern("EEE h:mm a").withZone(ZoneId.systemDefault())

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
    // this task's own conversation with the assistant (the same one as on the PC's task page)
    val draft = remember(taskId) { repo.sessionFor(snap, "task", taskId) }
    val cs = snap.sessions.firstOrNull { it.focus_kind == "task" && it.focus_id == taskId } ?: draft
    val msgs = snap.chat.filter { cs.owns(it) }
    val list = rememberLazyListState()
    var chatOpen by rememberSaveable(taskId) { mutableStateOf(false) }
    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text(task?.title ?: "Task", maxLines = 1) },
                navigationIcon = { IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Back") } },
            )
        },
        snackbarHost = { SnackbarHost(snackbar) },
        // the task's chat opens as a sheet over the task; swipe it down to get back
        floatingActionButton = {
            if (task != null) ExtendedFloatingActionButton(onClick = { chatOpen = true }, containerColor = Brand.Violet, contentColor = Color.Black) {
                Text("✦  Chat" + if (msgs.any { it.local_state == "waiting" || it.local_state == "sending" }) " · thinking…" else "",
                    fontWeight = FontWeight.SemiBold)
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
            item { Steps(task) { items -> act("Saved") { repo.updateChecklist(task.id, items) } } }
            if (task.notes.isNotBlank()) item { TaskNotes(task.notes.substringBefore("## How to approach it").trim()) }
            (task.ai ?: app.tempus.data.AiSuggest()).let { ai -> item {
                Suggests(ai, onResearch = { act("Researching on your PC") { repo.researchTask(task.id) } }) { step -> act("Added") {
                    repo.updateChecklist(task.id, task.checklist + app.tempus.data.ChecklistItem(java.util.UUID.randomUUID().toString().take(8), step))
                } }
            } }
            item { Spacer(Modifier.height(72.dp)) }  // room for the Chat button
        }
    }
    if (chatOpen && task != null) TaskChatSheet(repo, snap, cs, msgs, act) { chatOpen = false }
}

/** This task's conversation, full height over the task page. Swipe down (or back) to return to the task. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun TaskChatSheet(repo: Repository, snap: Snapshot, cs: app.tempus.data.RChatSession, msgs: List<app.tempus.data.RChat>,
                          act: (String, suspend () -> Unit) -> Unit, onClose: () -> Unit) {
    val sheet = rememberModalBottomSheetState(skipPartiallyExpanded = true)
    val list = rememberLazyListState()
    LaunchedEffect(msgs.size) { if (msgs.isNotEmpty()) list.animateScrollToItem(msgs.size) }
    ModalBottomSheet(onDismissRequest = onClose, sheetState = sheet, containerColor = Brand.Mist) {
        Box(Modifier.fillMaxWidth().fillMaxHeight(0.92f)) {
        SpaceBackdrop(strength = 0.75f)
        Column(Modifier.fillMaxSize().imePadding()) {
            Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp), verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text("Chat about this task", fontWeight = FontWeight.SemiBold)
                    Text("Swipe down to go back to the task", fontSize = 11.sp, color = Brand.Muted)
                }
                AskFirstToggle(repo)
            }
            HorizontalDivider(color = Brand.Line, modifier = Modifier.padding(top = 8.dp))
            LazyColumn(Modifier.weight(1f).fillMaxWidth(), state = list, contentPadding = PaddingValues(16.dp),
                verticalArrangement = Arrangement.spacedBy(14.dp)) {
                if (msgs.isEmpty()) item { Text("Ask it to break this down, move it, or tell it what “done” means. It changes the task itself and shows you what changed.",
                    color = Brand.Muted, fontSize = 13.sp) }
                assistantMessages(msgs, repo, cs, snap, act)
            }
            AssistantInput(repo, cs, act, placeholder = "About this task: ask, add context, “not today”…")
        }
        }
    }
}

/** Steps: tick them, tap one to write what you did or your approach (the assistant reads it). */
@Composable
private fun Steps(t: RTask, onSave: (List<app.tempus.data.ChecklistItem>) -> Unit) {
    if (t.checklist.isEmpty()) return
    var openId by remember { mutableStateOf<String?>(null) }
    val done = t.checklist.count { it.done }
    SoftCard(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("Steps", fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(1f))
                Text("$done/${t.checklist.size}", fontSize = 12.sp, color = Brand.Muted)
            }
            LinearProgressIndicator({ done / t.checklist.size.toFloat() }, Modifier.fillMaxWidth().padding(vertical = 4.dp),
                color = Status.Progress, trackColor = Brand.Raised)
            t.checklist.forEach { c ->
                Row(Modifier.fillMaxWidth().clickable { openId = if (openId == c.id) null else c.id }.padding(vertical = 4.dp),
                    verticalAlignment = Alignment.CenterVertically) {
                    Checkbox(c.done, { v -> onSave(t.checklist.map { if (it.id == c.id) it.copy(done = v) else it }) },
                        colors = CheckboxDefaults.colors(checkedColor = Status.Progress, checkmarkColor = Color.Black))
                    Text(c.title + if (c.notes.isNotBlank()) "  ✎" else "", Modifier.weight(1f),
                        color = if (c.done) Brand.Muted else Brand.Ink, fontSize = 14.sp)
                }
                if (openId == c.id) {
                    var note by remember(c.id) { mutableStateOf(c.notes) }
                    OutlinedTextField(note, { note = it }, Modifier.fillMaxWidth().padding(start = 12.dp), minLines = 2,
                        placeholder = { Text("What you did, your approach, what's left…") })
                    TextButton(onClick = { onSave(t.checklist.map { if (it.id == c.id) it.copy(notes = note) else it }); openId = null },
                        modifier = Modifier.padding(start = 4.dp)) { Text("Save note") }
                }
            }
        }
    }
}

/** Tempus's suggestions (apart from your notes): how to approach it, tips, and steps you can add. */
@Composable
private fun Suggests(ai: app.tempus.data.AiSuggest, onResearch: () -> Unit, onAdd: (String) -> Unit) {
    val uri = androidx.compose.ui.platform.LocalUriHandler.current
    StatusCard(Brand.Violet, Modifier.fillMaxWidth()) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text("TEMPUS SUGGESTS", fontSize = 11.sp, fontWeight = FontWeight.SemiBold, letterSpacing = 0.8.sp, color = Brand.Violet)
            if (ai.approach.isNotBlank()) Text(ai.approach, fontSize = 14.sp)
            ai.tips.forEach { Text("•  $it", fontSize = 14.sp, color = Brand.Muted) }
            ai.steps.forEach { step ->
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(step, Modifier.weight(1f), fontSize = 14.sp)
                    TextButton(onClick = { onAdd(step) }) { Text("Add") }
                }
            }
            if (ai.research.isNotEmpty()) {
                Text("FROM RESEARCH", fontSize = 10.sp, fontWeight = FontWeight.SemiBold, letterSpacing = 0.8.sp, color = Brand.Muted)
                ai.research.forEach { r ->
                    Text(r.tip, fontSize = 14.sp)
                    Text("${r.title} ↗", fontSize = 11.sp, color = Brand.Violet, modifier = Modifier.clickable { runCatching { uri.openUri(r.url) } })
                }
            }
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("Change your notes and these follow.", Modifier.weight(1f), fontSize = 11.sp, color = Brand.Muted)
                TextButton(onClick = onResearch) { Text("Research this task") }
            }
        }
    }
}

/** Your notes on the task (yours only; Tempus's suggestions are in their own card). */
@Composable
private fun TaskNotes(notes: String) {
    SoftCard(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            notes.lines().filter { it.isNotBlank() }.forEach { line ->
                when {
                    line.startsWith("## ") -> Text(line.removePrefix("## ").uppercase(), fontSize = 11.sp, fontWeight = FontWeight.SemiBold,
                        color = Brand.Violet, letterSpacing = 0.8.sp, modifier = Modifier.padding(top = 6.dp))
                    line.startsWith("- ") -> Text("•  " + line.removePrefix("- "), fontSize = 14.sp)
                    else -> Text(line, fontSize = 14.sp)
                }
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
            if (t.context.isNotEmpty()) {
                Text("What Tempus knows", style = MaterialTheme.typography.labelLarge)
                t.context.forEach { (k, v) -> Text("• ${k.replace('_', ' ')}: $v", style = MaterialTheme.typography.bodyMedium) }
            }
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
            Text(when (cs.status) { "proposed" -> "PROPOSED CHANGES"; "applied" -> "APPLIED"; "revised" -> "REPLACED BY A NEWER PROPOSAL"; else -> "DISCARDED" },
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
            if (open) TalkMoreRow()
        }
    }
}
