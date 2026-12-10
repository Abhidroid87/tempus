package app.tempus.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import app.tempus.data.PlayCardM
import app.tempus.data.Repository
import app.tempus.data.Snapshot

/** The playbook on the phone: today's experiment (you answer it), the ladder, research finds to approve, what works. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun HabitsSection(repo: Repository, snap: Snapshot, act: (String, suspend () -> Unit) -> Unit) {
    val pb = snap.playbook
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        StatusCard(Brand.Violet, Modifier.fillMaxWidth()) {
            Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("TODAY'S EXPERIMENT", fontSize = 10.sp, fontWeight = FontWeight.SemiBold, letterSpacing = 1.sp, color = Brand.Violet)
                val t = pb.today
                if (t == null) {
                    Text("Nothing today: the day is full or nothing fits right now. Tempus checks again tomorrow morning.",
                        color = Brand.Muted, fontSize = 14.sp)
                } else {
                    Text(t.label, fontSize = 15.sp, lineHeight = 20.sp,
                        modifier = Modifier.clickable(enabled = t.task_id != null) { UiRequests.task.value = t.task_id })
                    t.why.forEach { Text("•  $it", fontSize = 12.sp, color = Brand.Muted) }
                    when (t.answer) {
                        "ok" -> Text("You're in.", color = Status.Progress, fontSize = 13.sp)
                        "removed" -> Text("Taken off today's plan.", color = Brand.Muted, fontSize = 13.sp)
                        else -> FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                            Button(onClick = { act("You're in") { repo.playbookToday("ok") } },
                                colors = ButtonDefaults.buttonColors(containerColor = Status.Progress, contentColor = Color.Black)) { Text("Sounds good") }
                            OutlinedButton(onClick = { act("Not today, no problem") { repo.playbookToday("not_today") } }) { Text("Not today") }
                            TextButton(onClick = { act("Noted: it comes up less") { repo.playbookToday("not_for_me") } }) { Text("Not for me") }
                        }
                    }
                }
            }
        }
        pb.cards.firstOrNull { it.levels.isNotEmpty() && it.status == "active" }?.let { l -> Ladder(l) }
        val proposed = pb.cards.filter { it.status == "proposed" }
        if (proposed.isNotEmpty()) Text("Found by research: approve what you'd like to try", fontSize = 12.sp, color = Brand.Muted)
        proposed.forEach { c ->
            PlayTile(c) {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Button(onClick = { act("Added to your playbook") { repo.playbookSet(c.key, "active") } }) { Text("Try it") }
                    TextButton(onClick = { act("Declined") { repo.playbookSet(c.key, "declined") } }) { Text("No thanks") }
                }
            }
        }
        Text("Your techniques", fontSize = 12.sp, color = Brand.Muted)
        pb.cards.filter { it.status in setOf("active", "off") }.forEach { c ->
            PlayTile(c) {
                TextButton(onClick = { act(if (c.status == "off") "Turned on" else "Turned off") { repo.playbookSet(c.key, if (c.status == "off") "active" else "off") } },
                    contentPadding = PaddingValues(0.dp)) { Text(if (c.status == "off") "Turn on" else "Turn off") }
            }
        }
        if (pb.cards.isEmpty()) EmptyHint("Your playbook appears after the next sync with your PC.")
        if (pb.fields.isNotEmpty()) SoftCard(Modifier.fillMaxWidth()) {
            Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text("What Tempus researches", fontWeight = FontWeight.SemiBold)
                Text("Your own struggles and wishes first each week, then one of these fields in turn. Every find keeps its real source; you approve it first.",
                    fontSize = 12.sp, color = Brand.Muted)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    pb.fields.forEach { f -> Pill(f.name, false) {} }
                }
                pb.method?.let { Text("How it picks:", fontSize = 11.sp, color = Brand.Muted); ReferenceLine(it) }
            }
        }
        Spacer(Modifier.height(110.dp))
    }
}

@Composable
private fun Ladder(l: PlayCardM) {
    SoftCard(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(l.name, fontWeight = FontWeight.SemiBold)
            l.levels.forEachIndexed { i, step ->
                val n = i + 1
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Box(Modifier.size(22.dp).clip(CircleShape).background(when {
                        n < l.level -> Status.Done
                        n == l.level -> Status.Progress
                        else -> Brand.Raised
                    }), contentAlignment = Alignment.Center) {
                        Text("$n", fontSize = 11.sp, color = if (n <= l.level) Color.Black else Brand.Muted, fontWeight = FontWeight.Bold)
                    }
                    Text(step, Modifier.padding(start = 10.dp), fontSize = 13.sp, color = if (n == l.level) Brand.Ink else Brand.Muted)
                }
            }
            Text("Three in a row moves you up; two skipped moves you back. On a hard day it's one step easier.", fontSize = 11.sp, color = Brand.Muted)
        }
    }
}

@Composable
private fun PlayTile(c: PlayCardM, actions: @Composable () -> Unit) {
    SoftCard(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(5.dp)) {
            Text(c.name, fontWeight = FontWeight.SemiBold, color = if (c.status == "off") Brand.Muted else Brand.Ink)
            if (c.what.isNotBlank()) Text(c.what, fontSize = 13.sp)
            if (c.why.isNotBlank()) Text(c.why, fontSize = 13.sp, color = Brand.Muted)
            if (c.evidence.isNotBlank()) Text(c.evidence + (c.source_url?.let { " · $it" } ?: ""), fontSize = 11.sp, color = Brand.Muted,
                maxLines = 2, overflow = TextOverflow.Ellipsis)
            c.references.forEach { ReferenceLine(it) }
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("Estimate for you  ", fontSize = 11.sp, color = Brand.Muted)
                LinearProgressIndicator({ c.estimate.toFloat() }, Modifier.weight(1f).height(5.dp).clip(RoundedCornerShape(3.dp)),
                    color = Status.Progress, trackColor = Brand.Raised)
                Text("  ${(c.estimate * 100).toInt()}%", fontSize = 11.sp)
            }
            c.fit.forEach { Text("•  $it", fontSize = 11.sp, color = Brand.Muted) }
            actions()
        }
    }
}

/** A study you can open: authors (year). Title. Venue. Read it. */
@Composable
fun ReferenceLine(r: app.tempus.data.Reference) {
    val uri = androidx.compose.ui.platform.LocalUriHandler.current
    Column(Modifier.clickable(enabled = r.url.isNotBlank()) { runCatching { uri.openUri(r.url) } }) {
        Text(listOfNotNull(r.authors.ifBlank { null }, r.year?.let { "($it)" }).joinToString(" ") +
            (if (r.authors.isNotBlank() || r.year != null) ". " else "") + r.title + (if (r.venue.isNotBlank()) ". ${r.venue}" else ""),
            fontSize = 11.sp, color = Brand.Ink, lineHeight = 15.sp)
        if (r.finding.isNotBlank()) Text(r.finding, fontSize = 11.sp, color = Brand.Muted, lineHeight = 15.sp)
        if (r.url.isNotBlank()) Text("Read it ↗", fontSize = 11.sp, color = Brand.Violet)
    }
}
