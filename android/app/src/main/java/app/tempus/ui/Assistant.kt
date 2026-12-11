package app.tempus.ui

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.Send
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Warning
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import app.tempus.data.RChat
import app.tempus.data.RChatSession
import app.tempus.data.Repository
import app.tempus.data.Snapshot
import app.tempus.data.ms
import kotlinx.serialization.json.put
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter

/*
 * The assistant on the phone: the same conversations as the PC (Chat page and each task's chat). The PC
 * runs the assistant; the phone sends your message through the outbox and shows what really happened
 * (change cards with Undo, or Apply/Discard in "ask first" mode). An open conversation is full screen:
 * no tab bar, the input sits on the keyboard.
 */

private val HM = DateTimeFormatter.ofPattern("h:mm a").withZone(ZoneId.systemDefault())
private val DAY = DateTimeFormatter.ofPattern("EEE h:mm a").withZone(ZoneId.systemDefault())

/** The Chat tab: your conversations, or one open conversation (full screen). */
@Composable
fun ChatTab(repo: Repository, snap: Snapshot, act: (String, suspend () -> Unit) -> Unit) {
    var openKey by remember { mutableStateOf<String?>(null) }
    var draft by remember { mutableStateOf<RChatSession?>(null) }
    var picking by remember { mutableStateOf(false) }
    var hidden by remember { mutableStateOf(repo.settings.hiddenChats.split(",").toSet()) }
    var confirmDelete by remember { mutableStateOf<RChatSession?>(null) }
    val sessions = snap.sessions.filter { it.id.toString() !in hidden }
    val prefill = UiRequests.chat.value
    LaunchedEffect(prefill) {
        if (prefill != null) { draft = repo.sessionFor(snap, "general"); openKey = draft!!.key(); picking = false }
    }
    val current = openKey?.let { k -> snap.sessions.firstOrNull { it.key() == k || (it.client_key != null && "c:${it.client_key}" == k) } ?: draft?.takeIf { it.key() == k } }
    DisposableEffect(current != null) { UiRequests.fullScreen.value = current != null; onDispose { UiRequests.fullScreen.value = false } }
    if (current != null) {
        Conversation(repo, snap, current, act, onBack = { openKey = null; draft = null }, prefill = prefill.also { UiRequests.chat.value = null })
        return
    }
    Column(Modifier.fillMaxSize().padding(horizontal = 20.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
        Row(Modifier.fillMaxWidth().padding(top = 12.dp), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text("Assistant", fontSize = 26.sp, fontWeight = FontWeight.SemiBold)
                Text(when {
                    snap.pc.state != "online" -> "Your PC is off; it answers when it's back"
                    snap.pc.listening == "realtime" -> "Your PC is online and listening live"
                    snap.pc.listening == "watching" -> "Your PC is online and checks for your messages every 15 s"
                    snap.pc.listening == "off" -> "Your PC is online but not listening: run tempus supabase setup"
                    else -> "Your PC is online"
                }, fontSize = 12.sp, color = if (snap.pc.state == "online" && snap.pc.listening != "off") Status.Progress else Brand.Muted)
            }
            Box(Modifier.clip(RoundedCornerShape(50)).background(Brand.Violet).clickable { picking = true }
                .padding(horizontal = 16.dp, vertical = 10.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Icon(Icons.Filled.Add, null, tint = Color.Black, modifier = Modifier.size(18.dp))
                    Text("New chat", color = Color.Black, fontWeight = FontWeight.SemiBold, modifier = Modifier.padding(start = 4.dp))
                }
            }
        }
        if (picking) StartPicker(repo, snap) { cs -> draft = cs; openKey = cs.key(); picking = false }
        else if (sessions.isEmpty()) EmptyHint("No conversations yet. Start one: plan your day, add a task, or ask anything.")
        LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp), contentPadding = PaddingValues(bottom = 110.dp)) {
            items(sessions, key = { it.id }) { cs ->
                val kind = chatKind(cs.focus_kind)
                SoftCard(Modifier.fillMaxWidth().clickable { openKey = cs.key() }) {
                  Column {
                    Row(Modifier.padding(14.dp), verticalAlignment = Alignment.CenterVertically) {
                        Box(Modifier.size(36.dp).clip(CircleShape).background(Brand.Raised), contentAlignment = Alignment.Center) {
                            Text(focusGlyph(cs.focus_kind), fontSize = 16.sp)
                        }
                        Column(Modifier.weight(1f).padding(start = 12.dp)) {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Text(kind.first.uppercase(), fontSize = 9.sp, fontWeight = FontWeight.SemiBold, letterSpacing = 0.6.sp, color = kind.second,
                                    modifier = Modifier.clip(RoundedCornerShape(4.dp)).background(kind.second.copy(alpha = 0.15f)).padding(horizontal = 5.dp, vertical = 1.dp))
                                Text(cs.title, fontWeight = FontWeight.Medium, maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.padding(start = 6.dp))
                            }
                            Text(cs.focus_label + (if (cs.pending > 0) " · ${cs.pending} waiting" else ""), fontSize = 12.sp, color = Brand.Muted, maxLines = 1)
                        }
                        if (cs.updated_at.isNotBlank()) Text(runCatching { DAY.format(Instant.ofEpochMilli(ms(cs.updated_at))) }.getOrDefault(""),
                            fontSize = 11.sp, color = Brand.Muted)
                    }
                    val link = openFocus(cs)
                    if (confirmDelete?.id == cs.id) Row(Modifier.fillMaxWidth().padding(start = 14.dp, end = 8.dp, bottom = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                        Text("Delete this chat?", Modifier.weight(1f), fontSize = 13.sp, color = Status.Missed)
                        TextButton(onClick = { confirmDelete = null }) { Text("Keep") }
                        TextButton(onClick = {
                            confirmDelete = null; hidden = hidden + cs.id.toString()
                            act("Chat deleted") { repo.deleteChat(cs) }
                        }) { Text("Delete", color = Status.Missed) }
                    } else if (link != null || cs.focus_kind == "general") Row(Modifier.fillMaxWidth().padding(start = 62.dp, end = 8.dp, bottom = 6.dp)) {
                        if (link != null) TextButton(onClick = link.second) { Text(link.first + " ↗", fontSize = 13.sp) }
                        Spacer(Modifier.weight(1f))
                        if (cs.focus_kind == "general") TextButton(onClick = { confirmDelete = cs }) { Text("Delete", fontSize = 13.sp, color = Brand.Muted) }
                    }
                  }
                }
            }
        }
    }
}

private fun RChatSession.key() = client_key?.let { "c:$it" } ?: "id:$id"
/** Which kind of chat at a glance (same labels as the PC). */
private fun chatKind(kind: String): Pair<String, Color> = when (kind) {
    "task" -> "Task" to Status.Planned; "new_task" -> "New task" to Status.Planned; "goal" -> "Goal" to Brand.Violet
    "day" -> "Day plan" to Status.Paused; "plan" -> "Plan" to Status.Paused; else -> "Chat" to Brand.Muted
}

/** "Open task" / "Open goal" for a chat about one, else null. */
private fun openFocus(cs: RChatSession): Pair<String, () -> Unit>? = when {
    cs.focus_kind == "task" && cs.focus_id != null -> "Open task" to { UiRequests.task.value = cs.focus_id }
    cs.focus_kind == "goal" && !cs.focus_slug.isNullOrBlank() -> "Open goal" to { UiRequests.goal.value = cs.focus_slug }
    else -> null
}

private fun focusGlyph(kind: String) = when (kind) { "day" -> "◷"; "task" -> "✓"; "goal" -> "◎"; "new_task" -> "+"; else -> "✦" }

/** What a new chat is about: choosing first means the assistant never has to guess. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun StartPicker(repo: Repository, snap: Snapshot, onStart: (RChatSession) -> Unit) {
    val now = System.currentTimeMillis()
    val upcoming = snap.blocks.filter { it.task_id != null && it.status in setOf("planned", "active") && ms(it.end_at) > now }
        .distinctBy { it.task_id }.take(8)
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            listOf(Triple("day", "Plan my day", "◷"), Triple("new_task", "New task", "+"), Triple("general", "Just chat", "✦")).forEach { (k, l, g) ->
                SoftCard(Modifier.weight(1f).clickable { onStart(repo.sessionFor(snap, k)) }) {
                    Column(Modifier.padding(12.dp)) {
                        Text(g, fontSize = 18.sp, color = Brand.Violet)
                        Text(l, fontWeight = FontWeight.Medium, fontSize = 13.sp)
                    }
                }
            }
        }
        if (upcoming.isNotEmpty()) {
            Text("A scheduled task", fontSize = 12.sp, color = Brand.Muted)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                upcoming.forEach { b ->
                    Box(Modifier.clip(RoundedCornerShape(50)).border(1.dp, Status.of(b).copy(alpha = 0.6f), RoundedCornerShape(50))
                        .clickable { onStart(repo.sessionFor(snap, "task", b.task_id)) }.padding(horizontal = 12.dp, vertical = 7.dp)) {
                        Text("${HM.format(Instant.ofEpochMilli(ms(b.start_at)))} ${b.title}", fontSize = 13.sp, maxLines = 1)
                    }
                }
            }
        }
        if (snap.goals.isNotEmpty()) {
            Text("A goal", fontSize = 12.sp, color = Brand.Muted)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                snap.goals.forEach { g ->
                    Box(Modifier.clip(RoundedCornerShape(50)).border(1.dp, Brand.Line, RoundedCornerShape(50))
                        .clickable { UiRequests.goal.value = g.slug }.padding(horizontal = 12.dp, vertical = 7.dp)) {  // its own page and chat
                        Text(g.title, fontSize = 13.sp)
                    }
                }
            }
        }
    }
}

/** One open conversation, full screen: header, messages, input on the keyboard. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun Conversation(repo: Repository, snap: Snapshot, cs: RChatSession, act: (String, suspend () -> Unit) -> Unit,
                 onBack: () -> Unit, prefill: String? = null) {
    val msgs = snap.chat.filter { cs.owns(it) }
    val list = rememberLazyListState()
    val typing = WindowInsets.isImeVisible
    LaunchedEffect(msgs.size, typing) { if (msgs.isNotEmpty()) list.animateScrollToItem(msgs.size) }
    Box(Modifier.fillMaxSize().background(Brand.Mist)) {
    SpaceBackdrop(strength = 0.75f)
    Column(Modifier.fillMaxSize()) {
        Row(Modifier.fillMaxWidth().statusBarsPadding().padding(horizontal = 12.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Back") }
            Column(Modifier.weight(1f)) {
                Text(cs.title, fontWeight = FontWeight.SemiBold, maxLines = 1, overflow = TextOverflow.Ellipsis)
                Text(cs.focus_label, fontSize = 12.sp, color = Brand.Muted, maxLines = 1)
            }
            openFocus(cs)?.let { (label, go) -> TextButton(onClick = go) { Text(label + " ↗", fontSize = 13.sp) } }
            AskFirstToggle(repo)
        }
        HorizontalDivider(color = Brand.Line)
        LazyColumn(Modifier.weight(1f).fillMaxWidth(), state = list, contentPadding = PaddingValues(16.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp)) {
            if (msgs.isEmpty()) item { AiText(opener(snap, cs)) }
            assistantMessages(msgs, repo, cs, snap, act)
        }
        AssistantInput(repo, cs, act, prefill = prefill)
    }
    }
}

/** Messages for a list (used by the conversation and by the task page). */
fun LazyListScope.assistantMessages(msgs: List<RChat>, repo: Repository, cs: RChatSession, snap: Snapshot, act: (String, suspend () -> Unit) -> Unit) {
    items(msgs, key = { it.id }) { m ->
        if (m.role == "user") UserBubble(m, onRetry = { act("Sent again") { repo.assistantSend(cs, m.content, repo.settings.chatMode) } })
        else Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            if (m.content.isNotBlank()) AiText(m.content)
            m.card?.let { AssistantCard(it, m, repo, cs, act) }
        }
    }
    val last = msgs.lastOrNull()
    if (last != null && last.role == "user" && last.local_state?.startsWith("error") != true) item {
        val waited = System.currentTimeMillis() - ms(last.created_at)
        ThinkingAura(when {
            last.local_state == "sending" -> "Sending… (it goes out when you're online)"
            snap.pc.state != "online" -> "Your PC is off. Tempus answers when it's back on."
            snap.pc.listening == "off" -> "Your PC isn't listening for the phone. On the PC: tempus supabase setup, then tempus up."
            waited > 2 * 60_000 -> "Still waiting for your PC. If this stays, check the PC is running the latest Tempus (tempus up)."
            else -> "Tempus is working on it on your PC…"
        })
    }
}

@Composable
private fun AiText(text: String) {
    Row(verticalAlignment = Alignment.Top) {
        Box(Modifier.padding(top = 3.dp).size(18.dp).clip(CircleShape)
            .background(Brush.linearGradient(listOf(Brand.VioletTop, Brand.Violet))), contentAlignment = Alignment.Center) {
            Text("✦", fontSize = 10.sp, color = Color.Black)
        }
        Text(text, Modifier.padding(start = 10.dp), fontSize = 15.sp, lineHeight = 21.sp, color = Brand.Ink)
    }
}

@Composable
private fun UserBubble(m: RChat, onRetry: () -> Unit) {
    val error = m.local_state?.startsWith("error") == true
    Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.End) {
        Box(Modifier.widthIn(max = 300.dp).clip(RoundedCornerShape(18.dp, 18.dp, 4.dp, 18.dp))
            .background(if (error) Status.Missed.copy(alpha = 0.18f) else Brand.Raised)
            .border(1.dp, if (error) Status.Missed.copy(alpha = 0.6f) else Brand.Line, RoundedCornerShape(18.dp, 18.dp, 4.dp, 18.dp))
            .padding(horizontal = 14.dp, vertical = 10.dp)) {
            Text(m.content, fontSize = 15.sp, color = Brand.Ink)
        }
        if (error) Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(top = 4.dp)) {
            Text(m.local_state!!.removePrefix("error:").trim().ifBlank { "Your PC couldn't run this." }, fontSize = 11.sp, color = Status.Missed)
            TextButton(onClick = onRetry) { Text("Try again", fontSize = 12.sp) }
        } else if (m.created_at.isNotBlank()) Text(runCatching { HM.format(Instant.ofEpochMilli(ms(m.created_at))) }.getOrDefault(""),
            fontSize = 10.sp, color = Brand.Muted, modifier = Modifier.padding(top = 2.dp, end = 4.dp))
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun AssistantCard(card: app.tempus.data.ChatCard, m: RChat, repo: Repository, cs: RChatSession, act: (String, suspend () -> Unit) -> Unit) {
    val id = m.id.removePrefix("chat-").toLongOrNull()
    when (card.kind) {
        "changes" -> {
            val color = when (card.status) { "applied" -> Status.Progress; "pending" -> Status.Planned; "applying", "undoing" -> Brand.Violet; else -> Brand.Muted }
            StatusCard(color, Modifier.fillMaxWidth().padding(start = 28.dp)) {
                Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text(when (card.status) {
                        "applied" -> "CHANGED"; "pending" -> "WAITING FOR APPLY"; "applying" -> "APPLYING…"; "undoing" -> "UNDOING…"
                        "undone" -> "UNDONE"; else -> "REPLACED"
                    }, fontSize = 11.sp, fontWeight = FontWeight.SemiBold, color = color, letterSpacing = 0.8.sp)
                    card.lines.forEach { ln ->
                        Row(verticalAlignment = Alignment.Top) {
                            Icon(if (ln.ok) Icons.Filled.Check else Icons.Filled.Warning, null, Modifier.size(16.dp).padding(top = 2.dp),
                                tint = if (ln.ok) Status.Progress else Status.Missed)
                            Text(ln.text, Modifier.padding(start = 8.dp), fontSize = 14.sp)
                        }
                    }
                    if (card.status == "pending") {
                        card.actions.forEach { a ->
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Text(a.label, Modifier.weight(1f), fontSize = 12.sp, color = Brand.Muted)
                                IconButton(onClick = { act("Removed") { repo.assistantOp("pending.remove", cs) { put("action_id", a.id) } } },
                                    Modifier.size(28.dp)) { Icon(Icons.Filled.Close, "Remove", Modifier.size(14.dp), tint = Brand.Muted) }
                            }
                        }
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            Button(onClick = { act("Applying on your PC") { repo.assistantOp("apply", cs) } },
                                colors = ButtonDefaults.buttonColors(containerColor = Status.Progress, contentColor = Color.Black)) { Text("Apply") }
                            OutlinedButton(onClick = { act("Discarded") { repo.assistantOp("discard", cs) } }) { Text("Discard") }
                        }
                        TalkMoreRow()
                    }
                    if (card.status == "applied" && id != null) TextButton(onClick = { act("Undoing on your PC") { repo.assistantOp("undo", cs) { put("message_id", id) } } },
                        contentPadding = PaddingValues(0.dp)) { Text("Undo") }
                }
            }
        }
        "which" -> if (!card.answered && id != null) FlowRow(Modifier.padding(start = 28.dp), horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp)) {
            card.candidates.filter { it.kind == "task" }.forEach { c ->
                Box(Modifier.clip(RoundedCornerShape(50)).background(Brand.VioletSoft).border(1.dp, Brand.Violet.copy(alpha = 0.5f), RoundedCornerShape(50))
                    .clickable { act("Got it") { repo.assistantOp("choose", cs) { put("message_id", id); put("kind", "task"); put("id", c.id) } } }
                    .padding(horizontal = 12.dp, vertical = 7.dp)) { Text(c.title, fontSize = 13.sp) }
            }
            Box(Modifier.clip(RoundedCornerShape(50)).border(1.dp, Brand.Line, RoundedCornerShape(50))
                .clickable { act("Got it") { repo.assistantOp("choose", cs) { put("message_id", id); put("kind", "new") } } }
                .padding(horizontal = 12.dp, vertical = 7.dp)) { Text("Something new", fontSize = 13.sp, color = Brand.Muted) }
        }
    }
    if (card.pipeline.isNotEmpty()) HowItWorked(card)
}

private val STAGE = mapOf("route" to "Understood", "gather" to "Looked at", "plan" to "Planned", "check" to "Checked", "repair" to "Fixed",
    "apply" to "Applied", "learn" to "Learned", "answer" to "Answered", "context" to "Context", "preview" to "Previewed",
    "re-route" to "Re-routed", "hold" to "Held")

@Composable
private fun HowItWorked(card: app.tempus.data.ChatCard) {
    var open by remember { mutableStateOf(false) }
    Column(Modifier.padding(start = 28.dp)) {
        Text((if (open) "▾ " else "▸ ") + "How Tempus did this · %.1f s".format(card.pipeline.sumOf { it.ms } / 1000f),
            fontSize = 11.sp, color = Brand.Muted, modifier = Modifier.clickable { open = !open })
        AnimatedVisibility(open) {
            Column(Modifier.padding(top = 4.dp).clip(RoundedCornerShape(10.dp)).border(1.dp, Brand.Line, RoundedCornerShape(10.dp)).padding(8.dp),
                verticalArrangement = Arrangement.spacedBy(3.dp)) {
                card.pipeline.forEach { Text("${STAGE[it.stage] ?: it.stage} · ${it.detail}", fontSize = 11.sp, color = Brand.Muted) }
                if (card.trace.isNotEmpty()) Text("Skills: " + card.trace.joinToString(" · ") { t ->
                    t.skill + if (t.wrote.isNotEmpty()) " (wrote: ${t.wrote.joinToString(", ")})" else " (read)" }, fontSize = 11.sp, color = Brand.Muted)
            }
        }
    }
}

@Composable
internal fun AskFirstToggle(repo: Repository) {
    var ask by remember { mutableStateOf(repo.settings.chatMode == "ask") }
    Row(verticalAlignment = Alignment.CenterVertically) {
        Text("Ask first", fontSize = 11.sp, color = Brand.Muted)
        Switch(ask, { ask = it; repo.settings.chatMode = if (it) "ask" else "auto" }, Modifier.padding(start = 6.dp).height(24.dp),
            colors = SwitchDefaults.colors(checkedTrackColor = Brand.Violet))
    }
}

/** "Talk more" next to Apply / Discard: puts a start in the message box ("I like it, but …"); Tempus sees what it
 *  proposed and answers with a revised version that replaces it. */
object TalkBus { val text = mutableStateOf<String?>(null) }

private val TALK_STARTERS = listOf("I like it, but at a different time: ", "Make it shorter", "Not today, maybe ", "Why this?")

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun TalkMoreRow(onTalk: (String) -> Unit = { TalkBus.text.value = it }) {
    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
        OutlinedButton(onClick = { onTalk("I like it, but ") }, contentPadding = PaddingValues(horizontal = 12.dp, vertical = 4.dp)) {
            Icon(ChatBubbleIcon, null, Modifier.size(14.dp)); Spacer(Modifier.width(6.dp)); Text("Talk more", fontSize = 13.sp)
        }
        TALK_STARTERS.forEach { s ->
            Box(Modifier.clip(RoundedCornerShape(50)).border(1.dp, Brand.Line, RoundedCornerShape(50)).clickable { onTalk(s) }
                .padding(horizontal = 10.dp, vertical = 6.dp)) { Text(s.trimEnd(' ', ':'), fontSize = 12.sp, color = Brand.Muted) }
        }
    }
}

/** The message box: sits on the keyboard (the screen has no tab bar while a conversation is open). */
@Composable
fun AssistantInput(repo: Repository, cs: RChatSession, act: (String, suspend () -> Unit) -> Unit,
                   placeholder: String = "Message Tempus…", prefill: String? = null) {
    var text by remember { mutableStateOf(prefill ?: "") }
    LaunchedEffect(TalkBus.text.value) { TalkBus.text.value?.let { text = it; TalkBus.text.value = null } }
    Row(Modifier.fillMaxWidth().background(Brand.Mist).navigationBarsPadding().imePadding().padding(horizontal = 12.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically) {
        Row(Modifier.weight(1f).clip(RoundedCornerShape(24.dp)).background(Brand.Surface).border(1.dp, Brand.Line, RoundedCornerShape(24.dp))
            .padding(start = 4.dp, end = 4.dp), verticalAlignment = Alignment.CenterVertically) {
            MicButton(prompt = placeholder) { text = if (text.isBlank()) it else "$text $it" }
            TextField(text, { text = it }, Modifier.weight(1f), placeholder = { Text(placeholder, color = Brand.Muted) }, maxLines = 5,
                colors = TextFieldDefaults.colors(focusedContainerColor = Color.Transparent, unfocusedContainerColor = Color.Transparent,
                    focusedIndicatorColor = Color.Transparent, unfocusedIndicatorColor = Color.Transparent))
        }
        Box(Modifier.padding(start = 8.dp).size(46.dp).clip(CircleShape)
            .background(if (text.isNotBlank()) Brand.Violet else Brand.Raised)
            .clickable(enabled = text.isNotBlank()) { val t = text.trim(); text = ""; act("Sent") { repo.assistantSend(cs, t, repo.settings.chatMode) } },
            contentAlignment = Alignment.Center) {
            Icon(Icons.AutoMirrored.Filled.Send, "Send", tint = if (text.isNotBlank()) Color.Black else Brand.Muted, modifier = Modifier.size(20.dp))
        }
    }
}

private fun opener(snap: Snapshot, cs: RChatSession): String = when (cs.focus_kind) {
    "task" -> snap.tasks[cs.focus_id]?.let { "This chat is about “${it.title}” (${it.remaining_min} min left). What would you like to change or talk through?" }
        ?: "What would you like to do with this task?"
    "goal" -> "This chat is about one of your goals. Change its sessions, add something to practise, or talk it through."
    "day" -> "Let's plan your day. Tell me what you want to get done and any fixed times; I'll lay it out with breaks."
    "new_task" -> "What's the new task? Say roughly how long it takes and when (or “any time”)."
    else -> "Ask anything, plan something, or tell me what to change."
}
