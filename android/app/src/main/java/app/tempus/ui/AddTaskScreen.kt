package app.tempus.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.DateRange
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter

private val SHOWN = DateTimeFormatter.ofPattern("EEE d MMM, h:mm a")

/**
 * Add a task by hand (owner's reference form). Tempus places it unless you set a time; "Fixed" keeps
 * exactly that time like a meeting and moves the rest. Or hand it to the AI with "Ask Tempus instead".
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun AddTaskScreen(onClose: () -> Unit, onAskAi: (String) -> Unit,
                  onCreate: (title: String, notes: String, minutes: Int, startAt: String?, fixed: Boolean, importance: Int,
                             area: String, remind: Int?, alarm: Boolean, due: String?) -> Unit) {
    val ctx = LocalContext.current
    var title by remember { mutableStateOf("") }
    var notes by remember { mutableStateOf("") }
    var minutes by remember { mutableIntStateOf(30) }
    var at by remember { mutableStateOf<LocalDateTime?>(null) }
    var fixed by remember { mutableStateOf(false) }
    var due by remember { mutableStateOf<LocalDate?>(null) }
    var importance by remember { mutableIntStateOf(3) }
    var area by remember { mutableStateOf("work") }
    var remind by remember { mutableStateOf<Int?>(null) }
    var alarm by remember { mutableStateOf(false) }
    val canSave = title.isNotBlank()
    val save = {
        onCreate(title.trim(), notes.trim(), minutes, at?.atZone(ZoneId.systemDefault())?.toOffsetDateTime()?.toString(), fixed && at != null,
            importance, area, remind ?: if (fixed && at != null) 10 else null, alarm, due?.toString())
    }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).statusBarsPadding().navigationBarsPadding().imePadding()
        .padding(horizontal = 20.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
        Row(Modifier.fillMaxWidth().padding(top = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            CircleIcon(Icons.Filled.Close, "Close", onClose)
            Text("Add New Task", Modifier.weight(1f).padding(start = 14.dp), fontSize = 18.sp, fontWeight = FontWeight.SemiBold)
            if (canSave) CircleIcon(Icons.Filled.Check, "Create", { save() }, filled = true)
        }
        Label("Task title")
        Row(verticalAlignment = Alignment.CenterVertically) {
            Field(title, { title = it }, "e.g. Finish landing page design", Modifier.weight(1f))
            MicButton(prompt = "What's the task?") { title = it }
        }
        Label("Description")
        Field(notes, { notes = it }, "What should be done, links, anything useful", Modifier.fillMaxWidth().heightIn(min = 96.dp), single = false)
        Label("How long")
        Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            listOf(15, 25, 30, 45, 60, 90, 120).forEach { m -> Choice("${m}m", minutes == m) { minutes = m } }
        }
        Label("When")
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Choice("Tempus places it", at == null, Modifier.weight(1f)) { at = null; fixed = false }
            Choice(at?.format(SHOWN) ?: "Set a time…", at != null, Modifier.weight(1f)) {
                pickDateTime(ctx, at ?: LocalDateTime.now().plusHours(1).withMinute(0)) { at = it }
            }
        }
        if (at != null) Row(verticalAlignment = Alignment.CenterVertically) {
            Switch(fixed, { fixed = it })
            Column(Modifier.padding(start = 10.dp)) {
                Text("Fixed time (meeting)", fontWeight = FontWeight.Medium)
                Text("Keeps exactly this time; everything else moves", fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
        Label("Due date (optional)")
        Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(18.dp)).background(MaterialTheme.colorScheme.surface)
            .clickable {
                val d = due ?: LocalDate.now().plusDays(1)
                android.app.DatePickerDialog(ctx, { _, y, m, dd -> due = LocalDate.of(y, m + 1, dd) }, d.year, d.monthValue - 1, d.dayOfMonth).show()
            }.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
            Icon(Icons.Filled.DateRange, null, modifier = Modifier.size(18.dp)); Spacer(Modifier.width(10.dp))
            Text(due?.format(DateTimeFormatter.ofPattern("EEEE, MMM d")) ?: "No deadline", Modifier.weight(1f))
            if (due != null) TextButton(onClick = { due = null }) { Text("Clear") }
        }
        Label("Priority")
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            listOf(Triple(2, "Low", Color(0xFF2F9E6E)), Triple(3, "Medium", Color(0xFFF08A24)), Triple(4, "High", Color(0xFFF0506E))).forEach { (v, l, c) ->
                val on = importance == v
                Box(Modifier.weight(1f).clip(RoundedCornerShape(50)).background(if (on) c.copy(alpha = 0.18f) else c.copy(alpha = 0.06f))
                    .border(1.5.dp, if (on) c else c.copy(alpha = 0.35f), RoundedCornerShape(50)).clickable { importance = v }.padding(vertical = 10.dp),
                    contentAlignment = Alignment.Center) { Text(l, color = c, fontWeight = FontWeight.SemiBold) }
            }
        }
        Label("Area")
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            listOf("work", "learning", "health", "home", "money", "people").forEach { a ->
                val c = areaColor(a); val on = area == a
                Box(Modifier.clip(RoundedCornerShape(50)).background(if (on) c else c.copy(alpha = 0.12f)).clickable { area = a }
                    .padding(horizontal = 14.dp, vertical = 8.dp)) { Text(Areas.labels[a] ?: a, color = if (on) Color.White else c, fontWeight = FontWeight.Medium) }
            }
        }
        Label("Reminder")
        Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            listOf<Int?>(null, 5, 10, 15, 30, 60).forEach { m -> Choice(m?.let { "$it min before" } ?: "None", remind == m) { remind = m; if (m == null) alarm = false } }
        }
        if (remind != null) Row(verticalAlignment = Alignment.CenterVertically) {
            Switch(alarm, { alarm = it }); Text("Ring like an alarm", Modifier.padding(start = 10.dp))
        }
        Box(Modifier.fillMaxWidth().padding(top = 6.dp).clip(RoundedCornerShape(50))
            .background(Brush.horizontalGradient(if (canSave) listOf(Brand.VioletTop, Brand.Violet) else listOf(Brand.Raised, Brand.Raised)))
            .clickable(enabled = canSave) { save() }.padding(vertical = 17.dp), contentAlignment = Alignment.Center) {
            Text("Create Task", color = if (canSave) Brand.OnAccent else Brand.Muted, fontWeight = FontWeight.SemiBold, fontSize = 16.sp)
        }
        TextButton(onClick = { onAskAi(title.ifBlank { "" }) }, modifier = Modifier.align(Alignment.CenterHorizontally)) {
            Text("or just tell Tempus and let it ask what it needs →")
        }
        Spacer(Modifier.height(24.dp))
    }
}

@Composable
private fun Label(text: String) = Text(text, fontWeight = FontWeight.SemiBold, fontSize = 14.sp)

@Composable
private fun Field(value: String, onChange: (String) -> Unit, hint: String, modifier: Modifier = Modifier, single: Boolean = true) {
    OutlinedTextField(value, onChange, modifier, singleLine = single, shape = RoundedCornerShape(18.dp), placeholder = { Text(hint) },
        colors = OutlinedTextFieldDefaults.colors(unfocusedContainerColor = MaterialTheme.colorScheme.surface, focusedContainerColor = MaterialTheme.colorScheme.surface,
            unfocusedBorderColor = Color.Transparent))
}

@Composable
private fun Choice(text: String, on: Boolean, modifier: Modifier = Modifier, onClick: () -> Unit) {
    Box(modifier.clip(RoundedCornerShape(50)).background(if (on) Brand.Ink else MaterialTheme.colorScheme.surface).clickable(onClick = onClick)
        .padding(horizontal = 16.dp, vertical = 11.dp), contentAlignment = Alignment.Center) {
        Text(text, color = if (on) Brand.OnInk else MaterialTheme.colorScheme.onSurface, fontSize = 13.sp, fontWeight = FontWeight.Medium, maxLines = 1)
    }
}
