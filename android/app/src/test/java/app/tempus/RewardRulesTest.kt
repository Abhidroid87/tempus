package app.tempus

import app.tempus.rewards.RewardRules
import org.junit.Assert.assertEquals
import org.junit.Test

/** Must match api/tests (PC rewards.earned_minutes) exactly: the phone grants rewards offline. */
class RewardRulesTest {
    @Test fun matchesThePcRule() {
        assertEquals(12, RewardRules.earned(50, 60))
        assertEquals(0, RewardRules.earned(20, 60))   // abandoned: less than half done
        assertEquals(6, RewardRules.earned(30, 30))
        assertEquals(30, RewardRules.earned(200, 200)) // capped
        assertEquals(5, RewardRules.earned(10, 15))    // floor
        assertEquals("earn-block-42", RewardRules.earnId(42))
    }
}
