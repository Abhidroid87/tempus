package app.tempus.blocker

import android.content.Context
import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.tempus.data.Repository
import app.tempus.data.Snapshot
import app.tempus.data.ms
import app.tempus.sync.SyncWorker
import app.tempus.ui.MainActivity
import app.tempus.ui.TempusTheme
import kotlinx.coroutines.launch

/**
 * Shown instead of a blocked app. It doesn't just close the app: it pauses you for a few seconds,
 * names what you planned to do right now and why, and puts "go to my task" one tap away.
 * Outside focus blocks, earned minutes can unlock (after the pause); during a block they can't.
 */
class InterceptActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        val repo = Repository.get(this)
        val app = intent.getStringExtra(EXTRA_APP) ?: "this app"
        val reason = intent.getStringExtra(EXTRA_REASON) ?: ""
        setContent { TempusTheme { Surface(Modifier.fillMaxSize()) { Intercept(repo, app, reason) } } }
    }

    private fun home() = startActivity(Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_HOME).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))

    private fun openTempus(taskId: Long?) {
        startActivity(Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
            .apply { taskId?.let { putExtra(MainActivity.EXTRA_TASK, it) } })
        finish()
    }

    /**
     * Built from the one sec field study (PNAS 2023): the explicit "don't open it" choice did most of the
     * work, so "Back to my task" and "I'm done" work instantly; only unlocking waits, and the wait grows
     * with each attempt (ScreenZen-style). No guilt text, just the task you planned and an honest count.
     */
    @Composable
    private fun Intercept(repo: Repository, app: String, reason: String) {
        val snap by repo.snapshot.collectAsStateWithLifecycle(Snapshot())
        val now = remember { System.currentTimeMillis() }
        val attempts = remember { repo.settings.recordAttempt(now) }
        val lastHour = attempts.count { now - it < 3600_000L }
        val waitMs = (5_000L * lastHour).coerceIn(5_000L, 30_000L)
        val cur = snap.current(now)
        val next = snap.upcoming(now).firstOrNull()
        val inFocus = FocusPolicy(repo.settings).focusNow() != null
        var started by remember { mutableStateOf(false) }
        val pause by animateFloatAsState(if (started) 1f else 0f, tween(waitMs.toInt()), label = "pause")
        val scope = rememberCoroutineScope()
        LaunchedEffect(Unit) { started = true }
        BackHandler { home(); finish() }
        Column(
            Modifier.fillMaxSize().systemBarsPadding().padding(28.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp, Alignment.CenterVertically),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Text("You opened $app", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.SemiBold, textAlign = TextAlign.Center)
            Text("${ordinal(lastHour)} time this hour · ${attempts.size} today", style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
            val focusTask = cur?.takeIf { it.kind != "routine" }
            ElevatedCard(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(20.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    if (focusTask != null) {
                        Text("Right now you planned", style = MaterialTheme.typography.labelLarge)
                        Text(focusTask.title, style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.SemiBold)
                        Text("${((ms(focusTask.end_at) - now) / 60000).coerceAtLeast(0)} min left in this block")
                        val why = focusTask.task_id?.let { snap.tasks[it]?.why }?.ifBlank { null } ?: focusTask.why.ifBlank { null }
                        why?.let { Text("Why: $it", color = MaterialTheme.colorScheme.onSurfaceVariant) }
                    } else {
                        Text(reason.ifBlank { "This app is locked right now." }, style = MaterialTheme.typography.titleMedium)
                        next?.let { Text("Next up: ${it.title} at ${HM.format(java.time.Instant.ofEpochMilli(ms(it.start_at)))}") }
                    }
                }
            }
            Button(onClick = { openTempus(focusTask?.task_id ?: next?.task_id) }, modifier = Modifier.fillMaxWidth().height(52.dp)) {
                Text(if (focusTask != null) "Back to my task" else "Open my plan")
            }
            OutlinedButton(onClick = { home(); finish() }, modifier = Modifier.fillMaxWidth()) { Text("I'm done, close it") }
            Spacer(Modifier.height(8.dp))
            if (inFocus) {
                Text("Earned minutes unlock after this block. Finishing it earns more.", textAlign = TextAlign.Center,
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            } else if (snap.balance >= 5) {
                val spend = 10.coerceAtMost(snap.balance)
                if (pause < 1f) LinearProgressIndicator(progress = { pause }, Modifier.fillMaxWidth(0.5f))
                TextButton(enabled = pause >= 1f, onClick = {
                    scope.launch { repo.spend(spend, "Unlocked $app from the intercept screen"); SyncWorker.now(this@InterceptActivity); finish() }
                }) { Text("Use $spend earned min (${snap.balance} left)") }
            }
        }
    }

    companion object {
        const val EXTRA_APP = "app"
        const val EXTRA_REASON = "reason"
        private val HM = java.time.format.DateTimeFormatter.ofPattern("h:mm a").withZone(java.time.ZoneId.systemDefault())
        private fun ordinal(n: Int) = "$n" + when { n % 100 in 11..13 -> "th"; n % 10 == 1 -> "st"; n % 10 == 2 -> "nd"; n % 10 == 3 -> "rd"; else -> "th" }

        fun show(ctx: Context, appLabel: String, reason: String) = ctx.startActivity(
            Intent(ctx, InterceptActivity::class.java)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_NO_HISTORY)
                .putExtra(EXTRA_APP, appLabel).putExtra(EXTRA_REASON, reason),
        )
    }
}
