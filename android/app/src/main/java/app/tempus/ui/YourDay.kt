package app.tempus.ui

import androidx.compose.animation.animateContentSize
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.scale
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import app.tempus.data.DayInfo
import java.util.Calendar

private val TAGS = listOf(
    "good_pace" to "Good pace", "too_much" to "Too much work", "stressed" to "Stressful", "few_breaks" to "Not enough breaks",
    "many_breaks" to "Too many breaks", "blocks_too_long" to "Blocks too long", "blocks_too_short" to "Blocks too short",
    "too_little" to "Could do more",
)
private fun hours(m: Int) = if (m >= 60) "${m / 60}h${if (m % 60 > 0) " ${m % 60}m" else ""}" else "${m}m"

/** Today as Tempus planned it, shaped by your last review; in the evening it asks how the day felt. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun YourDayCard(day: DayInfo, act: (String, suspend () -> Unit) -> Unit, repeat: suspend (List<app.tempus.data.RepeatItem>) -> Unit = {},
                review: suspend (Int, String?, List<String>, String) -> Unit) {
    var sheet by remember { mutableStateOf(false) }
    val accent = MaterialTheme.colorScheme.primary
    val fill by animateFloatAsState((day.focus_min.toFloat() / day.style.focus_cap_min).coerceIn(0f, 1f), tween(900), label = "focus")
    val hour = Calendar.getInstance().get(Calendar.HOUR_OF_DAY)
    Column(
        Modifier.fillMaxWidth().clip(RoundedCornerShape(24.dp))
            .background(Brush.linearGradient(listOf(accent.copy(alpha = 0.16f), GoalColor.copy(alpha = 0.14f))))
            .padding(20.dp).animateContentSize(),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Text("YOUR DAY, PLANNED BY TEMPUS", style = MaterialTheme.typography.labelSmall, color = accent, letterSpacing = 1.sp)
        Text(if (hour < 12) "Good morning" else if (hour < 18) "Good afternoon" else "Good evening",
            style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.SemiBold)
        Text(day.summary, style = MaterialTheme.typography.bodyMedium)
        Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Row { Text("${hours(day.focus_min)} focus", Modifier.weight(1f), style = MaterialTheme.typography.labelMedium)
                Text("target ${hours(day.style.focus_cap_min)}", style = MaterialTheme.typography.labelMedium,
                    color = if (day.overloaded) Tier1 else MaterialTheme.colorScheme.onSurfaceVariant) }
            LinearProgressIndicator(progress = { fill }, Modifier.fillMaxWidth().height(8.dp).clip(RoundedCornerShape(4.dp)),
                color = if (day.overloaded) Tier1 else accent, trackColor = MaterialTheme.colorScheme.surface.copy(alpha = 0.7f))
        }
        if (day.since_review.isNotEmpty()) {
            Text("Changed after your last review", style = MaterialTheme.typography.labelMedium)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                day.since_review.forEach { AssistChip(onClick = {}, label = { Text(it) }) }
            }
        }
        day.experiment?.let { e ->
            Surface(shape = RoundedCornerShape(14.dp), color = MaterialTheme.colorScheme.surface.copy(alpha = 0.7f),
                border = androidx.compose.foundation.BorderStroke(1.dp, GoalColor.copy(alpha = 0.5f))) {
                Text("🧪 ${e.label}", Modifier.padding(10.dp), style = MaterialTheme.typography.bodySmall)
            }
        }
        if (day.repeat_offer.isNotEmpty()) {
            val keep = remember(day.repeat_offer) { mutableStateListOf<Int>().apply { addAll(day.repeat_offer.indices) } }
            Text("Same again tomorrow?", style = MaterialTheme.typography.titleSmall)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                day.repeat_offer.forEachIndexed { i, it -> FilterChip(i in keep, { if (i in keep) keep.remove(i) else keep.add(i) }, label = { Text(it.label) }) }
            }
            Button(enabled = keep.isNotEmpty(), onClick = {
                val items = day.repeat_offer.filterIndexed { i, _ -> i in keep }
                act("Added to tomorrow") { repeat(items) }
            }) { Text("Yes, repeat ${keep.size}") }
        }
        if (day.reviewed_today) Text("Reviewed. Tomorrow is shaped by it.", style = MaterialTheme.typography.labelMedium)
        else if (day.review_due) Button(onClick = { sheet = true }, Modifier.fillMaxWidth()) { Text("How did today go?") }
    }
    if (sheet) ReviewSheet(onDismiss = { sheet = false }) { r, h, t, n ->
        sheet = false
        act("Thanks. Your PC will reshape tomorrow") { review(r, h, t, n) }
    }
}

@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
private fun ReviewSheet(onDismiss: () -> Unit, onSend: (Int, String?, List<String>, String) -> Unit) {
    var rating by remember { mutableIntStateOf(0) }
    var helpful by remember { mutableStateOf<String?>(null) }
    var tags by remember { mutableStateOf(setOf<String>()) }
    var note by remember { mutableStateOf("") }
    ModalBottomSheet(onDismissRequest = onDismiss) {
        Column(Modifier.padding(horizontal = 24.dp).padding(bottom = 32.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
            Text("How did today feel?", style = MaterialTheme.typography.titleLarge)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                listOf("😣", "🙁", "😐", "🙂", "😄").forEachIndexed { i, face ->
                    val on = rating == i + 1
                    val grow by animateFloatAsState(if (on) 1.15f else 1f, label = "face")
                    Box(Modifier.weight(1f).height(52.dp).scale(grow).clip(RoundedCornerShape(14.dp))
                        .border(if (on) 2.dp else 1.dp, if (on) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.outlineVariant, RoundedCornerShape(14.dp))
                        .clickable { rating = i + 1 }, contentAlignment = Alignment.Center) { Text(face, fontSize = 24.sp) }
                }
            }
            Text("Did the plan help?", style = MaterialTheme.typography.titleSmall)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                listOf("yes" to "Yes", "somewhat" to "Somewhat", "no" to "No").forEach { (k, l) ->
                    FilterChip(helpful == k, { helpful = k }, label = { Text(l) })
                }
            }
            Text("Anything about how it was shaped?", style = MaterialTheme.typography.titleSmall)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                TAGS.forEach { (k, l) -> FilterChip(k in tags, { tags = if (k in tags) tags - k else tags + k }, label = { Text(l) }) }
            }
            OutlinedTextField(note, { note = it }, Modifier.fillMaxWidth(), minLines = 2,
                placeholder = { Text("In your own words: what made it hard or easy?") })
            Button(enabled = rating > 0, onClick = { onSend(rating, helpful, tags.toList(), note.trim()) }, modifier = Modifier.fillMaxWidth().height(50.dp)) {
                Text("Send")
            }
        }
    }
}


/** A detector noticed something (a task keeps sliding, or drift / frequent pausing). One card, never a popup. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun NudgeCard(n: app.tempus.data.RNudge, onOpenTask: (Long) -> Unit, onUse: (app.tempus.data.Suggestion) -> Unit = {},
              onChat: () -> Unit = {}, onWhy: (String) -> Unit = {}, onAnswer: (String) -> Unit) {
    Card(Modifier.fillMaxWidth(), shape = RoundedCornerShape(22.dp),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.secondaryContainer)) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            val offers = n.kind in setOf("freetime", "coach", "checkin") // Tempus proposing how to use time
            Text(when (n.kind) {
                "avoidance" -> "💡 Noticed something"; "freetime" -> "✨ Free time coming up"; "coach" -> "🧭 Tempus suggests"
                "checkin" -> "⏱ What are you doing now?"; "why" -> "💬 Tempus is asking"; else -> "👣 Quick check-in"
            }, style = MaterialTheme.typography.labelLarge)
            Text(n.message, style = MaterialTheme.typography.bodyMedium)
            if (offers) n.suggestions.forEach { sg ->
                OutlinedCard(onClick = { onUse(sg) }, modifier = Modifier.fillMaxWidth()) {
                    Column(Modifier.padding(12.dp)) {
                        Text(sg.title, fontWeight = FontWeight.Medium)
                        Text("${sg.minutes} min" + (if (sg.why.isNotBlank()) " · ${sg.why}" else ""), style = MaterialTheme.typography.bodySmall)
                    }
                }
            }
            if (n.evidence.isNotBlank()) Text("Noticed: ${n.evidence}", style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
            if (n.kind == "why") FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                app.tempus.data.WHY_REASONS.forEach { (k, l) -> AssistChip(onClick = { onWhy(k) }, label = { Text(l) }) }
            }
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                if (offers) Button(onClick = onChat) { Text(if (n.kind == "checkin") "Tell Tempus" else "Let's plan it together") }
                if (!offers) n.task_id?.let { id -> Button(onClick = { onAnswer("accepted"); onOpenTask(id) }) { Text(if (n.kind == "why") "Explain in chat" else "Talk it through") } }
                TextButton(onClick = { onAnswer("not_now") }) { Text(if (n.kind == "checkin") "I'm on a break" else "Not now") }
                if (!offers && n.kind != "why") TextButton(onClick = { onAnswer("wrong") }) { Text("That's wrong") }
                if (!offers && n.kind != "why") TextButton(onClick = { onAnswer("muted") }) { Text("Don't detect this") }
            }
        }
    }
}
