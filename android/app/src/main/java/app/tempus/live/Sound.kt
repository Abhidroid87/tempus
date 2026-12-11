package app.tempus.live

import android.content.Context
import android.media.AudioAttributes
import android.media.Ringtone
import android.media.RingtoneManager
import android.net.Uri
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.VibrationEffect
import android.os.Vibrator
import app.tempus.data.Settings

/**
 * Every sound Tempus makes, played here once. The notification channels are silent, so a block-start alarm
 * can't ring twice (the old Alarms channel sound + the alarm screen's ringtone did). Sounds are the ones you
 * picked in Settings → Sounds; the phone's default otherwise.
 */
object Sound {
    private var alarm: Ringtone? = null
    /** The block whose alarm is ringing (so opening the app can show its alarm screen); -1 = none. */
    @Volatile var ringingBlock: Long = -1; private set
    @Volatile var ringingTitle: String = ""; private set
    val ringing: Boolean get() = ringingBlock != -1L || alarm?.isPlaying == true
    private var vib: Vibrator? = null
    private val main = Handler(Looper.getMainLooper())
    private val autoStop = Runnable { stopAlarm() }

    fun toneUri(ctx: Context, alarmTone: Boolean): Uri? {
        val s = Settings(ctx)
        val v = if (alarmTone) s.alarmTone else s.chimeTone
        return when {
            v == "silent" -> null
            v.isNotBlank() -> Uri.parse(v)
            else -> RingtoneManager.getDefaultUri(if (alarmTone) RingtoneManager.TYPE_ALARM else RingtoneManager.TYPE_NOTIFICATION)
        }
    }

    fun toneName(ctx: Context, alarmTone: Boolean): String {
        val uri = toneUri(ctx, alarmTone) ?: return "Silent"
        return runCatching { RingtoneManager.getRingtone(ctx, uri)?.getTitle(ctx) }.getOrNull() ?: "Default"
    }

    /** The block-start alarm: loops until stopAlarm (or two minutes). Calling it again while ringing does nothing. */
    @Synchronized fun startAlarm(ctx: Context, blockId: Long = 0, title: String = "") {
        if (blockId != 0L) { ringingBlock = blockId; ringingTitle = title }
        if (alarm?.isPlaying == true) return
        if (ringingBlock == -1L) ringingBlock = 0
        val app = ctx.applicationContext
        alarm = toneUri(app, true)?.let { RingtoneManager.getRingtone(app, it) }?.apply {
            audioAttributes = AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ALARM)
                .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build()
            if (Build.VERSION.SDK_INT >= 28) isLooping = true
            play()
        }
        vib = app.getSystemService(Vibrator::class.java)
        vib?.vibrate(VibrationEffect.createWaveform(longArrayOf(0, 600, 600), 0))
        main.removeCallbacks(autoStop)
        main.postDelayed(autoStop, 120_000)
    }

    @Synchronized fun stopAlarm() {
        ringingBlock = -1; ringingTitle = ""
        main.removeCallbacks(autoStop)
        alarm?.stop(); alarm = null
        vib?.cancel(); vib = null
    }

    /** One short sound + buzz for a new alert in the Tempus notification. */
    fun chime(ctx: Context, strong: Boolean = false) {
        val app = ctx.applicationContext
        toneUri(app, false)?.let { uri ->
            runCatching {
                RingtoneManager.getRingtone(app, uri)?.apply {
                    audioAttributes = AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_NOTIFICATION_EVENT)
                        .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build()
                    play()
                }
            }
        }
        app.getSystemService(Vibrator::class.java)?.vibrate(
            VibrationEffect.createWaveform(if (strong) longArrayOf(0, 180, 120, 180) else longArrayOf(0, 120), -1))
    }
}
