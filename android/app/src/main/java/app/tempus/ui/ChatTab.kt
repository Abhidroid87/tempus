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
import kotlinx.serialization.json.jsonPrimitive

/**
 * Plan by talking: "I want to learn Spanish", "renew my passport this week". Your messages queue on the
 * phone; when your PC is on, its model answers one question at a time and proposes something you
 * confirm here. Task-specific talk lives on each task's page.
 */
@Composable
fun ChatTab(repo: Repository, snap: Snapshot, act: (String, suspend () -> Unit) -> Unit) {
    var text by remember { mutableStateOf("") }
    val list = rememberLazyListState()
    val msgs = snap.chat
    LaunchedEffect(msgs.size) { if (msgs.isNotEmpty()) list.animateScrollToItem(msgs.size - 1) }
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
            items(msgs, key = { it.id }) { m -> ChatBubble(m) { accept -> act(if (accept) "Confirmed" else "Declined") { repo.answerProposal(m.id, accept) } } }
            if (msgs.lastOrNull()?.role == "user") item {
                if (snap.pc.state == "online") ThinkingAura("Tempus is thinking it through…")
                else Text("Waiting for your PC to come online…", style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
        Surface(tonalElevation = 3.dp) {
            Row(Modifier.fillMaxWidth().imePadding().padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
                OutlinedTextField(text, { text = it }, Modifier.weight(1f), maxLines = 4, placeholder = { Text("What do you want to plan?") })
                IconButton(enabled = text.isNotBlank(), onClick = { val t = text.trim(); text = ""; act("Sent") { repo.chat(t) } }) {
                    Icon(Icons.AutoMirrored.Filled.Send, "Send")
                }
            }
        }
    }
}

@Composable
private fun ChatBubble(m: RChat, onAnswer: (Boolean) -> Unit) {
    val mine = m.role == "user"
    Row(Modifier.fillMaxWidth(), horizontalArrangement = if (mine) Arrangement.End else Arrangement.Start) {
        Column(
            Modifier.widthIn(max = 310.dp).background(
                if (mine) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.surfaceVariant, RoundedCornerShape(16.dp),
            ).padding(horizontal = 14.dp, vertical = 10.dp),
            verticalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            Text(m.content, color = if (mine) MaterialTheme.colorScheme.onPrimary else MaterialTheme.colorScheme.onSurfaceVariant)
            val card = m.card
            if (!mine && card?.kind == "proposal" && card.proposal != null) {
                val p = card.proposal
                fun f(k: String) = p[k]?.jsonPrimitive?.content?.takeIf { it.isNotBlank() && it != "null" }
                ElevatedCard(Modifier.fillMaxWidth()) {
                    Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        Text(when (f("kind")) { "goal" -> "Long-term goal"; "goal_item" -> "Lesson inside a goal"; "plan" -> "Plan"; else -> "Task" },
                            style = MaterialTheme.typography.labelSmall)
                        Text(f("title") ?: "", fontWeight = FontWeight.SemiBold)
                        listOfNotNull(f("schedule_text"), f("minutes")?.let { "$it min" }, f("time_windows"), f("deadline")?.let { "by $it" })
                            .joinToString(" · ").takeIf { it.isNotBlank() }?.let { Text(it, style = MaterialTheme.typography.bodySmall) }
                        f("why")?.let { Text("Why: $it", style = MaterialTheme.typography.bodySmall) }
                        if (card.answered) Text("Answered", style = MaterialTheme.typography.labelSmall)
                        else Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            Button(onClick = { onAnswer(true) }) { Text("Set it up") }
                            TextButton(onClick = { onAnswer(false) }) { Text("Not like this") }
                        }
                    }
                }
            }
        }
    }
}
