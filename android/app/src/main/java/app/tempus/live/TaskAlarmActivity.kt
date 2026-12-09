package app.tempus.live

import android.app.KeyguardManager
import android.content.Context
import android.content.Intent
import android.media.AudioAttributes
import android.media.Ringtone
import android.media.RingtoneManager
import android.os.Build
import android.os.Bundle
import android.os.VibrationEffect
import android.os.Vibrator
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
 * Shown through a full-screen notification on the Alarms channel (see Reminders.startAlarm).
 */
class TaskAlarmActivity : ComponentActivity() {
    private var ring: Ringtone? = null
    private var vib: Vibrator? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (Build.VERSION.SDK_INT >= 27) { setShowWhenLocked(true); setTurnScreenOn(true) }
        getSystemService(KeyguardManager::class.java)?.requestDismissKeyguard(this, null)
        val blockId = intent.getLongExtra(EXTRA_BLOCK, -1)
        startRinging()
        lifecycleScope.launch { delay(120_000); stopRinging() }
        val repo = Repository.get(this)
        setContent {
            TempusTheme {
                var title by remember { mutableStateOf(intent.getStringExtra(EXTRA_TITLE) ?: "Time for your next block") }
                var detail by remember { mutableStateOf("") }
                var taskId by remember { mutableStateOf<Long?>(null) }
                LaunchedEffect(blockId) {
                    val snap = repo.snapshot.first()
                    snap.blocks.firstOrNull { it.id == blockId }?.let { b ->
                        val hm = DateTimeFormatter.ofPattern("HH:mm").withZone(ZoneId.systemDefault())
                        title = b.title
                        val t = b.task_id?.let { snap.tasks[it] }
                        taskId = b.task_id
                        detail = "${hm.format(Instant.ofEpochMilli(ms(b.start_at)))} – ${hm.format(Instant.ofEpochMilli(ms(b.end_at)))}" +
                            (t?.why?.takeIf { it.isNotBlank() }?.let { "\n$it" } ?: "") +
                            (t?.checklist?.firstOrNull { !it.done }?.let { "\nFirst: ${it.title}" } ?: "")
                    }
                }
                Column(
                    Modifier.fillMaxSize().background(Brush.verticalGradient(listOf(Color(0xFF8F73FF), Brand.Violet, Color(0xFF3F2A9E))))
                        .systemBarsPadding().padding(28.dp),
                    horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(16.dp, Alignment.CenterVertically),
                ) {
                    Text("It's time", color = Color.White.copy(alpha = 0.8f), fontSize = 18.sp)
                    Text(title, color = Color.White, fontSize = 34.sp, fontWeight = FontWeight.Bold, textAlign = TextAlign.Center, lineHeight = 40.sp)
                    if (detail.isNotBlank()) Text(detail, color = Color.White.copy(alpha = 0.85f), textAlign = TextAlign.Center)
                    Spacer(Modifier.height(24.dp))
                    Button(onClick = { act { repo.snapshot.first().blocks.firstOrNull { it.id == blockId }?.let { repo.start(it) } } },
                        Modifier.fillMaxWidth().height(60.dp), shape = RoundedCornerShape(30.dp),
                        colors = ButtonDefaults.buttonColors(containerColor = Color.White, contentColor = Brand.Violet)) {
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
                    TextButton(onClick = { done() }) { Text("Not now", color = Color.White.copy(alpha = 0.8f)) }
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
        androidx.core.app.NotificationManagerCompat.from(this).cancel(NOTIFICATION_ID)
        finish()
    }

    private fun startRinging() {
        ring = RingtoneManager.getRingtone(this, RingtoneManager.getDefaultUri(RingtoneManager.TYPE_ALARM))?.apply {
            audioAttributes = AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ALARM).build()
            if (Build.VERSION.SDK_INT >= 28) isLooping = true
            play()
        }
        vib = getSystemService(Vibrator::class.java)
        vib?.vibrate(VibrationEffect.createWaveform(longArrayOf(0, 600, 600), 0))
    }

    private fun stopRinging() {
        ring?.stop(); ring = null
        vib?.cancel(); vib = null
    }

    override fun onDestroy() { stopRinging(); super.onDestroy() }

    companion object {
        const val EXTRA_BLOCK = "block_id"
        const val EXTRA_TITLE = "title"
        const val NOTIFICATION_ID = 5900
        fun intent(ctx: Context, blockId: Long, title: String) = Intent(ctx, TaskAlarmActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_NO_USER_ACTION)
            .putExtra(EXTRA_BLOCK, blockId).putExtra(EXTRA_TITLE, title)
    }
}
