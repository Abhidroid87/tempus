package app.tempus.live

import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import app.tempus.data.Repository
import app.tempus.data.ms
import app.tempus.sync.SyncWorker
import app.tempus.ui.MainActivity
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch

/** Handles the notification/widget buttons and the boundary alarms. Actions are queued like any tap. */
class LiveReceiver : BroadcastReceiver() {
    override fun onReceive(ctx: Context, intent: Intent) {
        val pending = goAsync()
        CoroutineScope(Dispatchers.IO).launch {
            try {
                val repo = Repository.get(ctx)
                val snap = repo.snapshot.first()
                val id = intent.getLongExtra(EXTRA_BLOCK, 0)
                val b = snap.blocks.firstOrNull { it.id == id } ?: Hub.current(snap)
                when (intent.action) {
                    START -> b?.let {
                        repo.start(it)
                        Sound.stopAlarm(); Hub.clearEvent(ctx, "remind")
                    }
                    DONE -> b?.let {
                        Hub.clearEvent(ctx)
                        val task = it.task_id?.let { t -> snap.tasks[t] }
                        val blockMin = ((ms(it.end_at) - ms(it.start_at)) / 60000).toInt()
                        // finished = this block covers what was left of the task
                        repo.complete(it, "balanced", finished = (task?.remaining_min ?: 0) <= blockMin, startedAt = snap.startedAt[it.id])
                    }
                    EXTEND -> b?.let { repo.extend(it, 10); Hub.clearEvent(ctx) }
                    PAUSE -> b?.takeIf { it.status == "active" }?.let { repo.pause(it, "break", "later", "paused from the notification", snap.startedAt[it.id]) }
                    RESUME -> b?.let { p ->  // the PC moved the rest of a paused task to a later block: start it now
                        (if (p.status == "paused") snap.resumeTarget(p, System.currentTimeMillis()) else p)?.let { repo.start(it) }
                    }
                }
                if (intent.action != REFRESH) SyncWorker.now(ctx)
                repo.refreshSurfaces()
            } finally {
                pending.finish()
            }
        }
    }

    companion object {
        const val REFRESH = "app.tempus.live.REFRESH"
        const val START = "app.tempus.live.START"
        const val DONE = "app.tempus.live.DONE"
        const val PAUSE = "app.tempus.live.PAUSE"
        const val RESUME = "app.tempus.live.RESUME"
        const val EXTEND = "app.tempus.live.EXTEND"
        private const val EXTRA_BLOCK = "block_id"

        fun intent(ctx: Context, action: String, blockId: Long) =
            Intent(ctx, LiveReceiver::class.java).setAction(action).putExtra(EXTRA_BLOCK, blockId)

        fun pending(ctx: Context, action: String, blockId: Long): PendingIntent = PendingIntent.getBroadcast(
            ctx, action.hashCode(), intent(ctx, action, blockId), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
    }
}
