package app.tempus.sync

import android.content.Context
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import app.tempus.data.Repository
import kotlinx.coroutines.flow.first
import java.util.concurrent.TimeUnit

/** Upload queued actions + refresh the mirror. Runs every 15 min with network, and right after each action. */
class SyncWorker(ctx: Context, params: WorkerParameters) : CoroutineWorker(ctx, params) {
    override suspend fun doWork(): Result {
        val repo = Repository.get(applicationContext)
        if (!repo.settings.configured || !repo.settings.signedIn || !repo.settings.autoSync) return Result.success()
        return try {
            repo.sync()
            repo.settings.lastSyncError = ""
            repo.refreshSurfaces() // blocker windows, live notification, widgets
            Result.success()
        } catch (e: Exception) {
            repo.settings.lastSyncError = "${e.javaClass.simpleName}: ${e.message ?: ""}".take(300)  // Settings → Connection check
            if (runAttemptCount < 5) Result.retry() else Result.failure()
        }
    }

    companion object {
        private val net = Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()

        fun schedule(ctx: Context) {
            if (!Repository.get(ctx).settings.autoSync) { WorkManager.getInstance(ctx).cancelUniqueWork("tempus-sync"); return }
            val periodic = PeriodicWorkRequestBuilder<SyncWorker>(15, TimeUnit.MINUTES).setConstraints(net).build()
            WorkManager.getInstance(ctx).enqueueUniquePeriodicWork("tempus-sync", ExistingPeriodicWorkPolicy.KEEP, periodic)
        }

        fun now(ctx: Context) {
            val once = OneTimeWorkRequestBuilder<SyncWorker>().setConstraints(net).build()
            WorkManager.getInstance(ctx).enqueueUniqueWork("tempus-sync-now", ExistingWorkPolicy.REPLACE, once)
        }
    }
}
