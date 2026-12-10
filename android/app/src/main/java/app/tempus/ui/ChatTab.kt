package app.tempus.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.Send
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import app.tempus.data.RChat
import app.tempus.data.Repository
import app.tempus.data.Snapshot
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put

/**
 * Plan by talking: "I want to learn Spanish", "renew my passport this week". Your messages queue on the
 * phone; when your PC is on, its model answers one question at a time and proposes something you
 * confirm here. Task-specific talk lives on each task's page.
 */
@OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
@Composable
fun ChatTab(repo: Repository, snap: Snapshot, act: (String, suspend () -> Unit) -> Unit) {
    var text by remember { mutableStateOf(UiRequests.chat.value ?: "") }
    LaunchedEffect(Unit) { UiRequests.chat.value = null }
    val list = rememberLazyListState()
    val msgs = snap.chat
    val typing = WindowInsets.isImeVisible
    LaunchedEffect(msgs.size, typing) { if (msgs.isNotEmpty()) list.animateScrollToItem(msgs.size - 1) }  // newest stays above the keyboard
    Column(Modifier.fillMaxSize()) {
        LazyColumn(Modifier.weight(1f).fillMaxWidth(), state = list, contentPadding = PaddingValues(16.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)) {
            if (msgs.isEmpty()) item {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("Plan with Tempus", style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.SemiBold)
                    Text("Tell it what you want to do. It asks what it needs, one question at a time, and sets it up after you confirm. " +
                        "Answers arrive when your PC is on.", color = MaterialTheme.colorScheme.onSurfaceVariant)
                    listOf("I want to learn Spanish", "Add a slot for gym on weekday mornings", "Plan my portfolio site by Friday").forEach {
                        SuggestionChip(onClick = { text = it }, label = { Text(it) })
                    }
                }
            }
            items(msgs, key = { it.id }) { m ->
                ChatBubble(m) { accept, edited -> act(if (accept) "Creating it on your PC" else "Discarded") { repo.answerProposal(m.id, accept, edited) } }
            }
            if (msgs.lastOrNull()?.role == "user") item {
                if (snap.pc.state == "online") ThinkingAura("Tempus is thinking it through…")
                else Text("Waiting for your PC to come online…", style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
        Surface(tonalElevation = 3.dp) {
            Row(Modifier.fillMaxWidth().imePadding().padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
                MicButton { text = it }
                OutlinedTextField(text, { text = it }, Modifier.weight(1f), maxLines = 4, shape = RoundedCornerShape(18.dp),
                    placeholder = { Text("Say or type what you want to plan") })
                IconButton(enabled = text.isNotBlank(), onClick = { val t = text.trim(); text = ""; act("Sent") { repo.chat(t) } }) {
                    Icon(Icons.AutoMirrored.Filled.Send, "Send")
                }
            }
        }
    }
}

@Composable
private fun ChatBubble(m: RChat, onAnswer: (Boolean, JsonObject?) -> Unit) {
    val mine = m.role == "user"
    Row(Modifier.fillMaxWidth(), horizontalArrangement = if (mine) Arrangement.End else Arrangement.Start) {
        Column(
            Modifier.widthIn(max = 330.dp).background(
                if (mine) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.surfaceVariant, RoundedCornerShape(18.dp),
            ).padding(horizontal = 14.dp, vertical = 10.dp),
            verticalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            Text(m.content, color = if (mine) MaterialTheme.colorScheme.onPrimary else MaterialTheme.colorScheme.onSurfaceVariant)
            val card = m.card
            if (!mine && card?.kind == "proposal" && card.proposal != null) DraftCard(card.proposal, card.answered, onAnswer)
        }
    }
}

/** The draft you agree on before anything exists: edit the title, time and steps, then Create. */
@Composable
private fun DraftCard(p: JsonObject, answered: Boolean, onAnswer: (Boolean, JsonObject?) -> Unit) {
    fun f(k: String) = p[k]?.jsonPrimitive?.content?.takeIf { it.isNotBlank() && it != "null" }
    var title by remember { mutableStateOf(f("title") ?: "") }
    var minutes by remember { mutableStateOf(f("minutes") ?: "") }
    val steps = remember { mutableStateListOf<String>().apply { (p["steps"] as? JsonArray)?.forEach { add(it.jsonPrimitive.content) } } }
    var newStep by remember { mutableStateOf("") }
    var startAt by remember { mutableStateOf(f("start_at")) } // "YYYY-MM-DDTHH:MM" local
    var fixed by remember { mutableStateOf(p["fixed"]?.jsonPrimitive?.content == "true") }
    var priority by remember { mutableStateOf(f("priority") ?: "normal") }
    val ctx = androidx.compose.ui.platform.LocalContext.current
    val area = f("area")
    val accent = areaColor(area)
    ElevatedCard(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text((when (f("kind")) { "goal" -> "Long-term goal"; "goal_item" -> "Lesson inside a goal"; "plan" -> "Plan"; else -> "Task" } + " · draft").uppercase(),
                    style = MaterialTheme.typography.labelSmall, modifier = Modifier.weight(1f))
                Text(Areas.labels[area] ?: "Other", color = accent, style = MaterialTheme.typography.labelMedium)
            }
            if (answered) Text(title, fontWeight = FontWeight.SemiBold)
            else OutlinedTextField(title, { title = it }, Modifier.fillMaxWidth(), singleLine = true, shape = RoundedCornerShape(14.dp))
            if (f("kind") == "task" && !answered) OutlinedTextField(minutes, { minutes = it.filter(Char::isDigit) }, label = { Text("Minutes") },
                singleLine = true, shape = RoundedCornerShape(14.dp), modifier = Modifier.width(140.dp))
            if (f("kind") == "task" && !answered) {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                    FilterChip(startAt == null, { startAt = null; fixed = false }, label = { Text("Tempus picks") })
                    FilterChip(startAt != null, {
                        val init = startAt?.let { java.time.LocalDateTime.parse(it) } ?: java.time.LocalDateTime.now().plusHours(1).withMinute(0)
                        pickDateTime(ctx, init) { startAt = it.toString().take(16) }
                    }, label = { Text(startAt?.replace("T", " ") ?: "Set a time…") })
                }
                if (startAt != null) Row(verticalAlignment = Alignment.CenterVertically) {
                    Switch(fixed, { fixed = it })
                    Text("Fixed (meeting): keep exactly this time", Modifier.padding(start = 8.dp), style = MaterialTheme.typography.bodySmall)
                }
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    listOf("normal" to "Normal", "high" to "High", "critical" to "Must happen").forEach { (k, l) ->
                        FilterChip(priority == k, { priority = k }, label = { Text(l) })
                    }
                }
            } else if (startAt != null) Text((if (fixed) "📌 Fixed at " else "Starts ") + startAt!!.replace("T", " "), style = MaterialTheme.typography.bodySmall)
            listOfNotNull(f("schedule_text"), f("time_windows")?.takeIf { it != "any" && startAt == null }, f("deadline")?.let { "by $it" })
                .joinToString(" · ").takeIf { it.isNotBlank() }?.let { Text(it, style = MaterialTheme.typography.bodySmall) }
            f("estimate_hint")?.let { Text("💡 $it", style = MaterialTheme.typography.bodySmall) }
            f("why")?.let { Text("Why: $it", style = MaterialTheme.typography.bodySmall) }
            if (steps.isNotEmpty() || (!answered && f("kind") in setOf("task", "goal_item"))) {
                Text("Steps we agree on", style = MaterialTheme.typography.labelLarge)
                steps.forEachIndexed { i, st ->
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Box(Modifier.size(22.dp).clip(CircleShape).background(accent), contentAlignment = Alignment.Center) {
                            Text("${i + 1}", color = Color.White, style = MaterialTheme.typography.labelSmall)
                        }
                        Text(st, Modifier.padding(start = 8.dp).weight(1f), style = MaterialTheme.typography.bodyMedium)
                        if (!answered) TextButton(onClick = { steps.removeAt(i) }) { Text("✕") }
                    }
                }
                if (!answered) OutlinedTextField(newStep, { newStep = it }, Modifier.fillMaxWidth(), singleLine = true,
                    placeholder = { Text("Add a step") }, shape = RoundedCornerShape(14.dp),
                    trailingIcon = { if (newStep.isNotBlank()) TextButton(onClick = { steps.add(newStep.trim()); newStep = "" }) { Text("Add") } })
            }
            if (answered) Text("Answered", style = MaterialTheme.typography.labelSmall)
            else Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(enabled = title.isNotBlank(), onClick = {
                    onAnswer(true, buildJsonObject {
                        put("title", title.trim())
                        minutes.toIntOrNull()?.let { put("minutes", it) }
                        put("steps", JsonArray(steps.map { JsonPrimitive(it) }))
                        put("start_at", startAt); put("fixed", fixed && startAt != null); put("priority", priority)
                        if (startAt != null) put("time_windows", "any")
                        if (fixed && startAt != null && p["remind_min"]?.jsonPrimitive?.intOrNull == null) put("remind_min", 10)
                    })
                }) { Text("Create") }
                TextButton(onClick = { onAnswer(false, null) }) { Text("Discard") }
            }
        }
    }
}
