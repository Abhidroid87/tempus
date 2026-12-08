package app.tempus.data

import android.content.Context
import android.content.SharedPreferences
import app.tempus.BuildConfig

/** Small key-value state shared with the blocker service (same process, read on every event). */
class Settings(ctx: Context) {
    private val p: SharedPreferences = ctx.getSharedPreferences("tempus", Context.MODE_PRIVATE)

    var supabaseUrl: String
        get() = p.getString("url", null)?.takeIf { it.isNotBlank() } ?: BuildConfig.SUPABASE_URL
        set(v) = p.edit().putString("url", v.trim().trimEnd('/')).apply()
    var anonKey: String
        get() = p.getString("anon", null)?.takeIf { it.isNotBlank() } ?: BuildConfig.SUPABASE_ANON_KEY
        set(v) = p.edit().putString("anon", v.trim()).apply()
    var accessToken: String? get() = p.getString("at", null); set(v) = p.edit().putString("at", v).apply()
    var refreshToken: String? get() = p.getString("rt", null); set(v) = p.edit().putString("rt", v).apply()
    var tokenExpiresAt: Long get() = p.getLong("exp", 0); set(v) = p.edit().putLong("exp", v).apply()
    var email: String? get() = p.getString("email", null); set(v) = p.edit().putString("email", v).apply()
    var lastSync: Long get() = p.getLong("last_sync", 0); set(v) = p.edit().putLong("last_sync", v).apply()

    /** Distractions are locked unless you've unlocked them with earned minutes (true), or only during focus (false). */
    var lockUnlessEarned: Boolean get() = p.getBoolean("lock_unless_earned", true); set(v) = p.edit().putBoolean("lock_unless_earned", v).apply()
    var unlockUntil: Long get() = p.getLong("unlock_until", 0); set(v) = p.edit().putLong("unlock_until", v).apply()
    var distracting: Set<String>
        get() = p.getStringSet("distracting", DEFAULT_DISTRACTING) ?: DEFAULT_DISTRACTING
        set(v) = p.edit().putStringSet("distracting", v).apply()
    /** Upcoming focus windows "startMs|endMs|title" (task blocks), refreshed after each sync/action. */
    var focusWindows: Set<String> get() = p.getStringSet("focus", emptySet()) ?: emptySet(); set(v) = p.edit().putStringSet("focus", v).apply()

    /** Times you hit the intercept screen (last 24 h): the honest count it shows, and what grows the wait. */
    fun recordAttempt(now: Long = System.currentTimeMillis()): List<Long> {
        val kept = (p.getString("attempts", "") ?: "").split(",").mapNotNull { it.toLongOrNull() }
            .filter { now - it < 24 * 3600_000L } + now
        p.edit().putString("attempts", kept.joinToString(",")).apply()
        return kept
    }

    val configured get() = supabaseUrl.startsWith("https://") && anonKey.isNotBlank()
    val signedIn get() = refreshToken != null

    fun signOut() = p.edit().remove("at").remove("rt").remove("exp").apply()

    companion object {
        val DEFAULT_DISTRACTING = setOf(
            "com.google.android.youtube", "com.instagram.android", "com.facebook.katana", "com.snapchat.android",
            "com.reddit.frontpage", "com.twitter.android", "com.zhiliaoapp.musically", "com.netflix.mediaclient",
            "in.startv.hotstar", "com.amazon.avod.thirdpartyclient",
        )
    }
}
