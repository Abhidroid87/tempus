package app.tempus.data

import android.app.AppOpsManager
import android.app.usage.UsageStatsManager
import android.content.Context
import android.os.Process
import java.util.Calendar

/** Today's per-app foreground time (Mindful's AppsUsageHelper idea, via UsageStatsManager). */
object Usage {
    fun allowed(ctx: Context): Boolean {
        val ops = ctx.getSystemService(Context.APP_OPS_SERVICE) as AppOpsManager
        return ops.unsafeCheckOpNoThrow(AppOpsManager.OPSTR_GET_USAGE_STATS, Process.myUid(), ctx.packageName) == AppOpsManager.MODE_ALLOWED
    }

    fun today(ctx: Context): List<Pair<String, Int>> {
        if (!allowed(ctx)) return emptyList()
        val usm = ctx.getSystemService(Context.USAGE_STATS_SERVICE) as UsageStatsManager
        val start = Calendar.getInstance().apply { set(Calendar.HOUR_OF_DAY, 0); set(Calendar.MINUTE, 0); set(Calendar.SECOND, 0) }.timeInMillis
        val pm = ctx.packageManager
        return usm.queryAndAggregateUsageStats(start, System.currentTimeMillis()).values
            .map { it.packageName to (it.totalTimeInForeground / 60000).toInt() }
            .filter { it.second >= 1 }
            .sortedByDescending { it.second }
            .take(10)
            .map { (pkg, m) -> (runCatching { pm.getApplicationLabel(pm.getApplicationInfo(pkg, 0)).toString() }.getOrDefault(pkg)) to m }
    }
}
