package app.tempus.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Close
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import app.tempus.data.RMoney
import app.tempus.data.Repository
import app.tempus.data.Snapshot
import java.time.LocalDate
import java.time.format.DateTimeFormatter

/**
 * Goals tab: your goals (habits and savings), money (log an expense in seconds, this month, what Tempus
 * makes of it) and stats. Money insights come from the PC (services/moneycoach.py), computed from your own
 * numbers, never guessed.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun GoalsTab(repo: Repository, snap: Snapshot, act: (String, suspend () -> Unit) -> Unit) {
    var section by rememberSaveable { mutableStateOf("Money") }
    Column(Modifier.fillMaxSize()) {
        Row(Modifier.fillMaxWidth().padding(start = 20.dp, end = 20.dp, top = 12.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(section, fontSize = 26.sp, fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(1f))
        }
        Row(Modifier.padding(horizontal = 20.dp, vertical = 10.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            listOf("Goals", "Habits", "Money", "Stats").forEach { s -> Pill(s, section == s) { section = s } }
        }
        when (section) {
            "Goals" -> GoalsSection(snap)
            "Habits" -> HabitsSection(repo, snap, act)
            "Money" -> MoneySection(repo, snap, act)
            else -> StatsScreen(snap)
        }
    }
}

@Composable
private fun GoalsSection(snap: Snapshot) {
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        val habits = snap.goals.filter { it.kind != "finance" && it.status == "active" }
        if (habits.isEmpty() && snap.moneyState.goals.isEmpty()) EmptyHint("No goals yet. Tell the assistant what you want to get better at or save for.")
        habits.forEach { g ->
            SoftCard(Modifier.fillMaxWidth().clickable { UiRequests.goal.value = g.slug }) {
                Box(Modifier.fillMaxWidth().height(2.dp).background(areaColor(g.area)))
                Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text(g.title, fontWeight = FontWeight.SemiBold, fontSize = 16.sp)
                    g.slot?.let { Text(if (it.days_text.isNotBlank()) "${it.days_text} ${it.start} · ${it.minutes} min" else "${it.minutes} min sessions",
                        fontSize = 12.sp, color = Brand.Muted) }
                    g.p_hit_target?.let { p ->
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            LinearProgressIndicator({ p.toFloat() }, Modifier.weight(1f).height(5.dp).clip(RoundedCornerShape(3.dp)),
                                color = if (p >= 0.6) Status.Progress else if (p >= 0.35) Status.Paused else Status.Missed, trackColor = Brand.Raised)
                            Text("  ${(p * 100).toInt()}% on track", fontSize = 12.sp, color = Brand.Muted)
                        }
                    }
                }
            }
        }
        snap.moneyState.goals.forEach { g -> SavingsTile(g, snap.moneyState.currency) }
        Spacer(Modifier.height(110.dp))
    }
}

@Composable
private fun SavingsTile(g: app.tempus.data.SavingsGoal, cur: String) {
    val pct = if (g.target > 0) (g.saved / g.target).toFloat().coerceIn(0f, 1f) else 0f
    SoftCard(Modifier.fillMaxWidth()) {
        Box(Modifier.fillMaxWidth().height(2.dp).background(Areas.color("money")))
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text("SAVING FOR", fontSize = 10.sp, fontWeight = FontWeight.SemiBold, letterSpacing = 1.sp, color = Areas.color("money"))
            Text(g.title, fontWeight = FontWeight.SemiBold, fontSize = 16.sp)
            LinearProgressIndicator({ pct }, Modifier.fillMaxWidth().height(6.dp).clip(RoundedCornerShape(3.dp)), color = Status.Progress, trackColor = Brand.Raised)
            Text("${money(g.saved, cur)} of ${money(g.target, cur)}" + (g.target_date?.let { " · by ${it.take(7)}" } ?: ""), fontSize = 12.sp, color = Brand.Muted)
        }
    }
}

private fun money(x: Double, cur: String) = cur + "%,.0f".format(x)

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun MoneySection(repo: Repository, snap: Snapshot, act: (String, suspend () -> Unit) -> Unit) {
    val ms = snap.moneyState
    val cur = ms.currency
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).imePadding().padding(horizontal = 20.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)) {
        QuickAdd(ms.categories.ifEmpty { listOf("food", "shopping", "transport", "bills", "fun", "health") }) { amount, dir, cat, need, note ->
            act("Logged; Tempus adds a note on what it means") { repo.addMoney(amount, dir, cat, need, note, LocalDate.now()) }
        }
        // this month
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            MoneyTile(Modifier.weight(1f), "SPENT", money(ms.month.spend, cur), Status.Missed)
            MoneyTile(Modifier.weight(1f), "EARNED", money(ms.month.income, cur), Status.Progress)
            MoneyTile(Modifier.weight(1f), "NET", money(ms.month.net, cur), if (ms.month.net >= 0) Status.Progress else Status.Missed)
        }
        if (ms.month.by_category.isNotEmpty()) SoftCard(Modifier.fillMaxWidth()) {
            Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("Where it went this month", fontWeight = FontWeight.SemiBold)
                val top = ms.month.by_category.values.maxOrNull() ?: 1.0
                ms.month.by_category.entries.take(6).forEach { (cat, v) ->
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(cat.replaceFirstChar { it.uppercase() }, Modifier.width(90.dp), fontSize = 13.sp, maxLines = 1)
                        Box(Modifier.weight(1f).height(8.dp).clip(RoundedCornerShape(4.dp)).background(Brand.Raised)) {
                            Box(Modifier.fillMaxHeight().fillMaxWidth((v / top).toFloat()).clip(RoundedCornerShape(4.dp)).background(Status.Planned))
                        }
                        Text("  ${money(v, cur)}", fontSize = 12.sp, color = Brand.Muted)
                    }
                }
            }
        }
        if (ms.insights.isNotEmpty()) StatusCard(Brand.Violet, Modifier.fillMaxWidth()) {
            Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("WHAT TEMPUS SEES", fontSize = 10.sp, fontWeight = FontWeight.SemiBold, letterSpacing = 1.sp, color = Brand.Violet)
                ms.insights.forEach { i ->
                    Text("✦  " + i.text, fontSize = 14.sp, lineHeight = 19.sp)
                    i.reference?.let { ReferenceLine(it) }
                }
            }
        }
        Text("Recent", fontWeight = FontWeight.SemiBold, modifier = Modifier.padding(top = 4.dp))
        if (snap.money.isEmpty()) EmptyHint("Nothing logged yet. Add what you spend as you go; Tempus learns your patterns.")
        snap.money.groupBy { it.occurred_on }.entries.take(14).forEach { (day, list) ->
            Text(runCatching { LocalDate.parse(day).format(DateTimeFormatter.ofPattern("EEE d MMM")) }.getOrDefault(day),
                fontSize = 12.sp, color = Brand.Muted)
            list.forEach { m -> MoneyRow(m, cur) { act("Removed") { repo.deleteMoney(m.id) } } }
        }
        Spacer(Modifier.height(110.dp))
    }
}

@Composable
private fun MoneyTile(modifier: Modifier, label: String, value: String, color: Color) {
    SoftCard(modifier) {
        Column(Modifier.padding(12.dp)) {
            Text(label, fontSize = 10.sp, fontWeight = FontWeight.SemiBold, letterSpacing = 1.sp, color = color)
            Text(value, fontSize = 17.sp, fontWeight = FontWeight.Bold, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
    }
}

@Composable
private fun MoneyRow(m: RMoney, cur: String, onDelete: () -> Unit) {
    Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp)).background(Brand.Surface).border(1.dp, Brand.Line, RoundedCornerShape(12.dp))
        .padding(horizontal = 12.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.size(8.dp).clip(CircleShape).background(when (m.necessity) { "essential" -> Status.Planned; "waste" -> Status.Missed; else -> Status.Paused }))
        Column(Modifier.weight(1f).padding(start = 10.dp)) {
            Text(m.category.replaceFirstChar { it.uppercase() } + if (m.note.isNotBlank()) " · ${m.note}" else "", fontSize = 14.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
            if (m.local) Text("sending to your PC…", fontSize = 11.sp, color = Brand.Muted)
        }
        Text((if (m.direction == "income") "+" else "−") + money(m.amount, cur), fontWeight = FontWeight.SemiBold,
            color = if (m.direction == "income") Status.Progress else Brand.Ink)
        if (!m.local) IconButton(onClick = onDelete, Modifier.size(28.dp)) { Icon(Icons.Filled.Close, "Delete", Modifier.size(14.dp), tint = Brand.Muted) }
    }
}

/** Log money in seconds: amount, category, how necessary, an optional note. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun QuickAdd(categories: List<String>, onAdd: (Double, String, String, String, String) -> Unit) {
    var amount by remember { mutableStateOf("") }
    var note by remember { mutableStateOf("") }
    var cat by remember { mutableStateOf(categories.firstOrNull { it == "food" } ?: categories.first()) }
    var need by remember { mutableStateOf("useful") }
    var income by remember { mutableStateOf(false) }
    val value = amount.toDoubleOrNull()
    SoftCard(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(if (income) "Money in" else "Spent", fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(1f))
                Pill("Expense", !income) { income = false }
                Spacer(Modifier.width(6.dp))
                Pill("Income", income) { income = true }
            }
            OutlinedTextField(amount, { amount = it.filter { c -> c.isDigit() || c == '.' } }, Modifier.fillMaxWidth(), singleLine = true,
                placeholder = { Text("Amount") }, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
                textStyle = LocalTextStyle.current.copy(fontSize = 22.sp, fontWeight = FontWeight.SemiBold))
            Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                categories.forEach { c -> Pill(c.replaceFirstChar { it.uppercase() }, cat == c) { cat = c } }
            }
            if (!income) Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                listOf("essential" to "Needed", "useful" to "Useful", "waste" to "Not needed").forEach { (k, l) -> Pill(l, need == k) { need = k } }
            }
            OutlinedTextField(note, { note = it }, Modifier.fillMaxWidth(), singleLine = true, placeholder = { Text("Note (optional): what was it?") })
            Box(Modifier.fillMaxWidth().clip(RoundedCornerShape(50))
                .background(if (value != null && value > 0) Brush.horizontalGradient(listOf(Status.Progress, Color(0xFF16C17A))) else Brush.horizontalGradient(listOf(Brand.Raised, Brand.Raised)))
                .clickable(enabled = value != null && value > 0) {
                    onAdd(value!!, if (income) "income" else "expense", cat, if (income) "useful" else need, note.trim())
                    amount = ""; note = ""
                }.padding(vertical = 14.dp), contentAlignment = Alignment.Center) {
                Text("Log it", color = if (value != null && value > 0) Color.Black else Brand.Muted, fontWeight = FontWeight.SemiBold)
            }
        }
    }
}
