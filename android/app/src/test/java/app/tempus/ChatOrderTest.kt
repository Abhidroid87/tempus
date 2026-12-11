package app.tempus

import app.tempus.data.CHAT_ORDER
import app.tempus.data.RChat
import org.junit.Assert.assertEquals
import org.junit.Test

class ChatOrderTest {
    private fun m(id: String, at: String) = RChat(id = id, role = "user", content = id, created_at = at)

    @Test fun `a message and its reply saved together keep their order, and unsent ones come last`() {
        val same = "2026-12-11T10:00:00+05:30"
        val shuffled = listOf(
            m("local-x", "2026-12-11T04:29:00Z"),           // still on the phone (its clock may even be behind)
            m("chat-12", same), m("chat-11", same),           // reply and question, same transaction time
            m("chat-10", "2026-12-11T09:59:00+05:30"),
        )
        assertEquals(listOf("chat-10", "chat-11", "chat-12", "local-x"), shuffled.sortedWith(CHAT_ORDER).map { it.id })
    }
}
