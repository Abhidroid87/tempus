package app.tempus.ui

import android.app.DatePickerDialog
import android.app.TimePickerDialog
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import app.tempus.data.RTask
import java.time.LocalDateTime
import java.time.ZoneId
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter

private val SHOW = DateTimeFormatter.ofPattern("EEE d MMM, HH:mm")

/** Pick a date then a time with the system pickers; returns local date-time. */
fun pickDateTime(ctx: android.content.Context, initial: LocalDateTime, onPicked: (LocalDateTime) -> Unit) {
    DatePickerDialog(ctx, { _, y, m, d ->
        TimePickerDialog(ctx, { _, h, min -> onPicked(LocalDateTime.of(y, m + 1, d, h, min)) },
            initial.hour, initial.minute, android.text.format.DateFormat.is24HourFormat(ctx)).show()
    }, initial.year, initial.monthValue - 1, initial.dayOfMonth).show()
}

/**
 * When it happens (Tempus picks, or a time you set; "Fixed" pins it like a meeting and the PC moves the
 * rest), how important it is, and the reminder (optionally ringing like an alarm). Saved with one tap.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun TimeSettingsCard(t: RTask, onSave: (notBefore: String?, fixed: Boolean, importance: Int, remindMin: Int?, alarm: Boolean) -> Unit) {
    val ctx = LocalContext.current
    val zone = ZoneId.systemDefault()
    var at by remember(t.id, t.not_before) {
        mutableStateOf(t.not_before?.let { ZonedDateTime.parse(it).withZoneSameInstant(zone).toLocalDateTime() })
    }
    var fixed by remember(t.id, t.fixed) { mutableStateOf(t.fixed) }
    var importance by remember(t.id, t.importance) { mutableIntStateOf(t.importance.coerceIn(3, 5)) }
    var remind by remember(t.id, t.remind_min) { mutableStateOf(t.remind_min) }
    var alarm by remember(t.id, t.alarm) { mutableStateOf(t.alarm) }
    val dirty = at?.atZone(zone)?.toInstant()?.toString() != t.not_before?.let { ZonedDateTime.parse(it).toInstant().toString() } ||
        fixed != t.fixed || importance != t.importance.coerceIn(3, 5) || remind != t.remind_min || alarm != t.alarm
    OutlinedCard(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text("Time, priority & reminder", fontWeight = FontWeight.SemiBold)
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                FilterChip(at == null, { at = null; fixed = false }, label = { Text("Tempus picks") })
                FilterChip(at != null, { pickDateTime(ctx, at ?: LocalDateTime.now().plusHours(1).withMinute(0)) { at = it } },
                    label = { Text(at?.format(SHOW) ?: "Set a time…") })
            }
            if (at != null) Row(verticalAlignment = Alignment.CenterVertically) {
                Switch(fixed, { fixed = it; if (it && remind == null) remind = 10 })
                Column(Modifier.padding(start = 10.dp)) {
                    Text("Fixed time (meeting)", style = MaterialTheme.typography.bodyMedium)
                    Text("Keeps exactly this time; everything else moves", style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
            Text("Priority", style = MaterialTheme.typography.labelLarge)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                listOf(3 to "Normal", 4 to "High", 5 to "Must happen").forEach { (v, l) -> FilterChip(importance == v, { importance = v }, label = { Text(l) }) }
            }
            Text("Reminder", style = MaterialTheme.typography.labelLarge)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                listOf(null, 5, 10, 15, 30, 60).forEach { m ->
                    FilterChip(remind == m, { remind = m; if (m == null) alarm = false }, label = { Text(m?.let { "$it min" } ?: "None") })
                }
            }
            if (remind != null) Row(verticalAlignment = Alignment.CenterVertically) {
                Switch(alarm, { alarm = it })
                Text("Ring like an alarm", Modifier.padding(start = 10.dp), style = MaterialTheme.typography.bodyMedium)
            }
            Button(enabled = dirty, onClick = {
                onSave(at?.atZone(zone)?.toOffsetDateTime()?.toString(), fixed && at != null, importance, remind, alarm)
            }) { Text("Save") }
        }
    }
}
