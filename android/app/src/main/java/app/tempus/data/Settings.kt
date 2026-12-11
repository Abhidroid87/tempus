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

    // ---- notifications (Settings → Notifications)
    /** Minutes before every task block to remind you (a task's own reminder wins); null = off. */
    var leadMin: Int? get() = p.getInt("lead_min", 5).takeIf { it > 0 }; set(v) = p.edit().putInt("lead_min", v ?: 0).apply()
    /** Auto sync (PC sync page): periodic worker, after each change, and the live listener. Off = Sync now only. */
    var autoSync: Boolean get() = p.getBoolean("auto_sync", true); set(v) = p.edit().putBoolean("auto_sync", v).apply()
    /** Chats deleted on this phone, hidden until the PC has removed them too. */
    var hiddenChats: String get() = p.getString("hidden_chats", "") ?: ""; set(v) = p.edit().putString("hidden_chats", v).apply()
    /** The last sync's error ("" when it worked), for Settings → Connection check. */
    var lastSyncError: String get() = p.getString("last_sync_error", "") ?: ""; set(v) = p.edit().putString("last_sync_error", v).apply()
    /** Queued actions Supabase refused last time (kept and retried; usually its updates weren't pushed). */
    var blockedOps: String get() = p.getString("blocked_ops", "") ?: ""; set(v) = p.edit().putString("blocked_ops", v).apply()
    /** Mirror tables this Supabase project doesn't have yet (skipped on the last sync). */
    var missingTables: String get() = p.getString("missing_tables", "") ?: ""; set(v) = p.edit().putString("missing_tables", v).apply()
    /** The one Tempus notification stays in the bar all the time (off: only while something is running or just happened). */
    var hubAlways: Boolean get() = p.getBoolean("hub_always", true); set(v) = p.edit().putBoolean("hub_always", v).apply()
    /** Sounds you picked (content:// URIs); "" = the phone's default, "silent" = no sound. */
    var alarmTone: String get() = p.getString("alarm_tone", "") ?: ""; set(v) = p.edit().putString("alarm_tone", v).apply()
    var chimeTone: String get() = p.getString("chime_tone", "") ?: ""; set(v) = p.edit().putString("chime_tone", v).apply()
    /** Free-time alerts from the gaps the PC planned (they fire even when the PC is off). */
    var notifyFree: Boolean get() = p.getBoolean("n_free", true); set(v) = p.edit().putBoolean("n_free", v).apply()
    /** "auto": the assistant changes things at once (Undo on the card); "ask": changes wait for Apply. */
    var chatMode: String get() = p.getString("chat_mode", "auto") ?: "auto"; set(v) = p.edit().putString("chat_mode", v).apply()
    /** Full-screen alarm when a block starts: "all" blocks, only "fixed" ones (meetings), or "off". */
    var startAlarm: String get() = p.getString("start_alarm", "all") ?: "all"; set(v) = p.edit().putString("start_alarm", v).apply()
    var notifyEnding: Boolean get() = p.getBoolean("n_ending", true); set(v) = p.edit().putBoolean("n_ending", v).apply()
    var notifyEnd: Boolean get() = p.getBoolean("n_end", true); set(v) = p.edit().putBoolean("n_end", v).apply()
    var morningAt: String get() = p.getString("morning_at", "08:00") ?: "08:00"; set(v) = p.edit().putString("morning_at", v).apply()
    var eveningAt: String get() = p.getString("evening_at", "20:30") ?: "20:30"; set(v) = p.edit().putString("evening_at", v).apply()
    var rituals: Boolean get() = p.getBoolean("n_rituals", true); set(v) = p.edit().putBoolean("n_rituals", v).apply()
    var quietFrom: String get() = p.getString("quiet_from", "22:30") ?: "22:30"; set(v) = p.edit().putString("quiet_from", v).apply()
    var quietTo: String get() = p.getString("quiet_to", "07:00") ?: "07:00"; set(v) = p.edit().putString("quiet_to", v).apply()

    /** Quiet hours: suggestions and "up next" stay silent then (reminders you set still ring). */
    fun quietNow(now: java.time.LocalTime = java.time.LocalTime.now()): Boolean {
        val a = java.time.LocalTime.parse(quietFrom); val b = java.time.LocalTime.parse(quietTo)
        return if (a <= b) now >= a && now < b else now >= a || now < b
    }

    /** One-off flags (e.g. "accepted_2026-12-09" after "I'm in" on the morning plan). */
    fun flag(key: String) = p.getBoolean(key, false)
    fun setFlag(key: String) = p.edit().putBoolean(key, true).apply()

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
