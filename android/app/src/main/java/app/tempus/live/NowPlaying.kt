package app.tempus.live

import android.content.Context
import android.support.v4.media.MediaMetadataCompat
import android.support.v4.media.session.MediaSessionCompat
import android.support.v4.media.session.PlaybackStateCompat
import androidx.core.app.NotificationCompat
import app.tempus.data.RBlock
import app.tempus.data.RTask
import app.tempus.ui.Areas
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter

/**
 * The running block as a "now playing" card: Android puts media sessions at the top of the
 * notification shade and on the lock screen, with a moving progress bar. Play/Pause = start/resume and
 * pause, Next = Done, plus a custom +10 min. Each control goes through LiveReceiver (same as the
 * notification buttons), so it works the same whether the app is open or not.
 */
object NowPlaying {
    private var session: MediaSessionCompat? = null
    private val HM = DateTimeFormatter.ofPattern("HH:mm").withZone(ZoneId.systemDefault())
    private const val PLUS10 = "plus10"

    private fun session(ctx: Context): MediaSessionCompat = session ?: MediaSessionCompat(ctx.applicationContext, "tempus-now").also { s ->
        s.setCallback(object : MediaSessionCompat.Callback() {
            private fun send(action: String) { runCatching { LiveReceiver.pending(ctx.applicationContext, action, current).send() } }
            override fun onPlay() = send(if (state == PlaybackStateCompat.STATE_PAUSED && paused) LiveReceiver.RESUME else LiveReceiver.START)
            override fun onPause() = send(LiveReceiver.PAUSE)
            override fun onSkipToNext() = send(LiveReceiver.DONE)
            override fun onCustomAction(action: String?, extras: android.os.Bundle?) { if (action == PLUS10) send(LiveReceiver.EXTEND) }
        })
        session = s
    }

    private var current = 0L
    private var state = PlaybackStateCompat.STATE_NONE
    private var paused = false

    fun notification(ctx: Context, n: NotificationCompat.Builder, b: RBlock, task: RTask?, start: Long, end: Long, now: Long): android.app.Notification {
        val s = session(ctx)
        current = b.id
        paused = b.status == "paused"
        state = if (b.status == "active") PlaybackStateCompat.STATE_PLAYING else PlaybackStateCompat.STATE_PAUSED
        val area = Areas.labels[task?.area ?: b.area] ?: "Tempus"
        s.setMetadata(MediaMetadataCompat.Builder()
            .putString(MediaMetadataCompat.METADATA_KEY_TITLE, b.title)
            .putString(MediaMetadataCompat.METADATA_KEY_ARTIST, when (b.status) {
                "active" -> "In progress · until ${HM.format(Instant.ofEpochMilli(end))}"
                "paused" -> "Paused · tap play to resume"
                else -> "Starts now · ${HM.format(Instant.ofEpochMilli(start))}–${HM.format(Instant.ofEpochMilli(end))}"
            })
            .putString(MediaMetadataCompat.METADATA_KEY_ALBUM, area)
            .putLong(MediaMetadataCompat.METADATA_KEY_DURATION, (end - start).coerceAtLeast(60_000))
            .build())
        val actions = PlaybackStateCompat.ACTION_PLAY or PlaybackStateCompat.ACTION_PAUSE or PlaybackStateCompat.ACTION_PLAY_PAUSE or
            PlaybackStateCompat.ACTION_SKIP_TO_NEXT
        s.setPlaybackState(PlaybackStateCompat.Builder().setActions(actions)
            .setState(state, (now - start).coerceIn(0, end - start), if (state == PlaybackStateCompat.STATE_PLAYING) 1f else 0f)
            .addCustomAction(PlaybackStateCompat.CustomAction.Builder(PLUS10, "+10 min", android.R.drawable.ic_input_add).build())
            .build())
        s.isActive = true
        // the buttons Android shows on older versions (newer ones read the playback state above)
        n.clearActions()
        if (b.status == "active") n.addAction(android.R.drawable.ic_media_pause, "Pause", LiveReceiver.pending(ctx, LiveReceiver.PAUSE, b.id))
        else n.addAction(android.R.drawable.ic_media_play, if (paused) "Resume" else "Start",
            LiveReceiver.pending(ctx, if (paused) LiveReceiver.RESUME else LiveReceiver.START, b.id))
        n.addAction(android.R.drawable.checkbox_on_background, "Done", LiveReceiver.pending(ctx, LiveReceiver.DONE, b.id))
        n.addAction(android.R.drawable.ic_input_add, "+10 min", LiveReceiver.pending(ctx, LiveReceiver.EXTEND, b.id))
        n.setStyle(androidx.media.app.NotificationCompat.MediaStyle().setMediaSession(s.sessionToken).setShowActionsInCompactView(0, 1, 2))
            .setProgress(0, 0, false)
        return n.build()
    }

    fun release() {
        session?.run { isActive = false; release() }
        session = null
    }
}
