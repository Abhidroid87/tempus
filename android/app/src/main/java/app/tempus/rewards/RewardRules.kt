package app.tempus.rewards

import kotlin.math.roundToInt

/**
 * Focus-for-leisure, identical to the PC's api/tempus/services/rewards.py (keep them in sync):
 * finishing at least half of a scheduled block earns 20% of its planned minutes (5..30) as unlock
 * time. Pausing, skipping or abandoning earns nothing. Earn ids are "earn-block-<blockId>", so the
 * phone's offline grant and the PC's record of the same block are one ledger row.
 */
object RewardRules {
    private const val SHARE = 0.2
    private const val MIN = 5
    private const val MAX = 30

    fun earned(actualMin: Int, plannedMin: Int): Int {
        if (plannedMin <= 0 || actualMin < plannedMin * 0.5) return 0
        return (plannedMin * SHARE).roundToInt().coerceIn(MIN, MAX)
    }

    fun earnId(blockId: Long) = "earn-block-$blockId"
}
