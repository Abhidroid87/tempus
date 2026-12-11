package app.tempus.live

import android.app.KeyguardManager
import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.lifecycleScope
import app.tempus.data.Repository
import app.tempus.data.ms
import app.tempus.sync.SyncWorker
import app.tempus.ui.Brand
import app.tempus.ui.MainActivity
import app.tempus.ui.TempusTheme
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter

/**
 * "It's time": a full-screen alarm when a block starts (over the lock screen and other apps), ringing
 * until you answer: Start now, Snooze 5 min, Open task, or Not now. Stops by itself after two minutes.
 * Shown through the Tempus notification on the silent Alarm channel (Reminders.startAlarm); the sound is Sound.kt.
 */
class TaskAlarmActivity : ComponentActivity() {

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (Build.VERSION.SDK_INT >= 27) { setShowWhenLocked(true); setTurnScreenOn(true) }
        getSystemService(KeyguardManager::class.java)?.requestDismissKeyguard(this, null)
        val blockId = intent.getLongExtra(EXTRA_BLOCK, -1)
        val askWhy = intent.getBooleanExtra(EXTRA_ASK_WHY, false)
        if (!askWhy) {  // "Not ready" from the reminder opens straight on the reasons, without ringing
            startRinging()
            lifecycleScope.launch { delay(120_000); stopRinging() }
        }
        val repo = Repository.get(this)
        setContent {
            TempusTheme {
                var title by remember { mutableStateOf(intent.getStringExtra(EXTRA_TITLE) ?: "Time for your next block") }
                var detail by remember { mutableStateOf("") }
                var taskId by remember { mutableStateOf<Long?>(null) }
                var why by remember { mutableStateOf(askWhy) }
                var note by remember { mutableStateOf("") }
                LaunchedEffect(blockId) {
                    val snap = repo.snapshot.first()
                    snap.blocks.firstOrNull { it.id == blockId }?.let { b ->
                        val hm = DateTimeFormatter.ofPattern("h:mm a").withZone(ZoneId.systemDefault())
                        title = b.title
                        val t = b.task_id?.let { snap.tasks[it] }
                        taskId = b.task_id
                        detail = "${hm.format(Instant.ofEpochMilli(ms(b.start_at)))} – ${hm.format(Instant.ofEpochMilli(ms(b.end_at)))}" +
                            (t?.why?.takeIf { it.isNotBlank() }?.let { "\n$it" } ?: "") +
                            (t?.checklist?.firstOrNull { !it.done }?.let { "\nFirst: ${it.title}" } ?: "")
                    }
                }
                Column(
                    Modifier.fillMaxSize().background(Brush.verticalGradient(listOf(Color(0xFF1F6B45), Color(0xFF0B3B26), Color(0xFF000000))))
                        .systemBarsPadding().padding(28.dp),
                    horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(16.dp, Alignment.CenterVertically),
                ) {
                    Text(if (why) "Not ready? Tell Tempus why" else "It's time", color = Color.White.copy(alpha = 0.8f), fontSize = 18.sp)
                    Text(title, color = Color.White, fontSize = 34.sp, fontWeight = FontWeight.Bold, textAlign = TextAlign.Center, lineHeight = 40.sp)
                    if (detail.isNotBlank()) Text(detail, color = Color.White.copy(alpha = 0.85f), textAlign = TextAlign.Center)
                    Spacer(Modifier.height(24.dp))
                    if (why) {
                        // the PC's model reads this in the task's chat, answers there, and plans around it
                        LaunchedEffect(Unit) { stopRinging() }
                        app.tempus.data.WHY_REASONS.chunked(2).forEach { row ->
                            Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                                row.forEach { (k, l) -> Choice(l, Modifier.weight(1f)) {
                                    act { repo.skipBlock(blockId.takeIf { it > 0 }, taskId, k, note) }
                                } }
                                if (row.size == 1) Spacer(Modifier.weight(1f))
                            }
                        }
                        androidx.compose.material3.OutlinedTextField(note, { note = it }, Modifier.fillMaxWidth(),
                            placeholder = { Text("Or say it in your words…", color = Color.White.copy(alpha = 0.6f)) }, maxLines = 3,
                            colors = androidx.compose.material3.OutlinedTextFieldDefaults.colors(focusedTextColor = Color.White, unfocusedTextColor = Color.White,
                                focusedBorderColor = Color.White.copy(alpha = 0.6f), unfocusedBorderColor = Color.White.copy(alpha = 0.3f)))
                        if (note.isNotBlank()) Button(onClick = { act { repo.skipBlock(blockId.takeIf { it > 0 }, taskId, "other", note) } },
                            Modifier.fillMaxWidth().height(52.dp), shape = RoundedCornerShape(26.dp),
                            colors = ButtonDefaults.buttonColors(containerColor = Brand.Violet, contentColor = Brand.OnAccent)) { Text("Send to Tempus") }
                        TextButton(onClick = { why = false }) { Text("Back", color = Color.White.copy(alpha = 0.8f)) }
                    } else {
                    Button(onClick = { act { repo.snapshot.first().blocks.firstOrNull { it.id == blockId }?.let { repo.start(it) } } },
                        Modifier.fillMaxWidth().height(60.dp), shape = RoundedCornerShape(30.dp),
                        colors = ButtonDefaults.buttonColors(containerColor = Brand.Violet, contentColor = Brand.OnAccent)) {
                        Text("Start now", fontSize = 18.sp, fontWeight = FontWeight.SemiBold)
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                        Choice("Snooze 5 min", Modifier.weight(1f)) { Reminders.snoozeStart(this@TaskAlarmActivity, blockId); done() }
                        Choice("Open task", Modifier.weight(1f)) {
                            startActivity(Intent(this@TaskAlarmActivity, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
                                .apply { taskId?.let { putExtra(MainActivity.EXTRA_TASK, it) } })
                            done()
                        }
                    }
                    Choice("Not ready…", Modifier.fillMaxWidth()) { stopRinging(); why = true }
                    TextButton(onClick = { done() }) { Text("Dismiss", color = Color.White.copy(alpha = 0.8f)) }
                    }
                }
            }
        }
    }

    @Composable
    private fun Choice(text: String, modifier: Modifier, onClick: () -> Unit) {
        Box(modifier.clip(RoundedCornerShape(26.dp)).background(Color.White.copy(alpha = 0.18f))
            .then(Modifier.padding(0.dp)), contentAlignment = Alignment.Center) {
            TextButton(onClick = onClick, Modifier.fillMaxWidth().height(52.dp)) { Text(text, color = Color.White, fontWeight = FontWeight.Medium) }
        }
    }

    private fun act(block: suspend () -> Unit) = lifecycleScope.launch { block(); SyncWorker.now(this@TaskAlarmActivity); done() }

    private fun done() {
        stopRinging()
        val app = applicationContext
        kotlinx.coroutines.CoroutineScope(kotlinx.coroutines.Dispatchers.IO).launch {  // back to the Tempus notification
            Hub.refresh(app, Repository.get(app).snapshot.first())
        }
        finish()
    }

    // One player for the whole app (Sound): if the alarm is already ringing from the notification, it keeps that one
    private fun startRinging() = Sound.startAlarm(this, intent.getLongExtra(EXTRA_BLOCK, -1), intent.getStringExtra(EXTRA_TITLE) ?: "")

    /** Volume keys silence it (the screen stays, so you can still answer). */
    override fun onKeyDown(keyCode: Int, event: android.view.KeyEvent?): Boolean {
        if (keyCode == android.view.KeyEvent.KEYCODE_VOLUME_DOWN || keyCode == android.view.KeyEvent.KEYCODE_VOLUME_UP) {
            if (Sound.ringing) { stopRinging(); return true }
        }
        return super.onKeyDown(keyCode, event)
    }

    private fun stopRinging() = Sound.stopAlarm()

    override fun onDestroy() { stopRinging(); super.onDestroy() }

    companion object {
        const val EXTRA_BLOCK = "block_id"
        const val EXTRA_TITLE = "title"
        const val EXTRA_ASK_WHY = "ask_why"
        const val NOTIFICATION_ID = Hub.ID
        fun intent(ctx: Context, blockId: Long, title: String, askWhy: Boolean = false) = Intent(ctx, TaskAlarmActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_NO_USER_ACTION)
            .putExtra(EXTRA_BLOCK, blockId).putExtra(EXTRA_TITLE, title).putExtra(EXTRA_ASK_WHY, askWhy)
    }
}
