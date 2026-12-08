package app.tempus.blocker

import app.tempus.data.Settings

/**
 * Tempus's rule for what to block right now. Plain function of settings + clock, so it's testable.
 *  - During a Tempus task block (active or scheduled now): distracting apps and short-form feeds are
 *    blocked, and earned minutes can't be spent (focus first).
 *  - Outside blocks, with "locked unless earned": they stay locked unless you've unlocked time.
 *  - Outside blocks, with "focus only": apps are open, but short-form feeds stay blocked unless unlocked.
 */
data class Decision(val block: Boolean, val message: String = "")

class FocusPolicy(private val s: Settings, private val clock: () -> Long = System::currentTimeMillis) {
    fun focusNow(): String? {
        val now = clock()
        return s.focusWindows.mapNotNull { w ->
            val parts = w.split("|", limit = 3)
            if (parts.size == 3 && parts[0].toLong() <= now && now < parts[1].toLong()) parts[2] else null
        }.firstOrNull()
    }

    private fun unlocked() = clock() < s.unlockUntil

    fun forApp(pkg: String): Decision {
        if (pkg !in s.distracting) return Decision(false)
        focusNow()?.let { return Decision(true, "Focus time: “$it”. Finish it to earn unlock minutes.") }
        if (s.lockUnlessEarned && !unlocked()) return Decision(true, "Locked. Earn unlock minutes by finishing a Tempus block.")
        return Decision(false)
    }

    fun forShorts(): Decision {
        focusNow()?.let { return Decision(true, "Short videos are off during “$it”.") }
        if (!unlocked()) return Decision(true, "Short videos are locked. Spend earned minutes in Tempus to unlock.")
        return Decision(false)
    }
}
