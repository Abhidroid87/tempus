package app.tempus.sync

import android.content.Context
import app.tempus.data.Repository
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.serialization.json.addJsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonArray
import kotlinx.serialization.json.putJsonObject
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import java.util.concurrent.TimeUnit

/**
 * While the app is open, it hears the PC as soon as something changes (Supabase Realtime over one
 * websocket): new chat replies, a moved block, a finished plan. Each change triggers one pull (debounced).
 * Closed when the app goes to the background; the periodic sync and alarms cover the rest.
 */
object Live {
    private val TABLES = listOf("tempus_blocks", "tempus_tasks", "tempus_chat", "tempus_chat_sessions", "tempus_sync_state", "tempus_comments")
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var socket: WebSocket? = null
    private var heartbeat: Job? = null
    private var pending: Job? = null
    private var wanted = false
    private val http = OkHttpClient.Builder().pingInterval(20, TimeUnit.SECONDS).build()

    fun start(ctx: Context) {
        if (!Repository.get(ctx).settings.autoSync) return  // Auto sync off: Sync now only
        wanted = true
        if (socket != null) return
        val repo = Repository.get(ctx)
        scope.launch {
            val s = repo.settings
            if (s.supabaseUrl.isBlank() || s.accessToken == null) return@launch
            runCatching { repo.api.ensureSession() }
            val url = s.supabaseUrl.trimEnd('/').replace("https://", "wss://") + "/realtime/v1/websocket?apikey=${s.anonKey}&vsn=1.0.0"
            socket = http.newWebSocket(Request.Builder().url(url).build(), object : WebSocketListener() {
                override fun onOpen(ws: WebSocket, response: Response) {
                    ws.send(buildJsonObject {
                        put("topic", "realtime:tempus-phone"); put("event", "phx_join"); put("ref", "1")
                        putJsonObject("payload") {
                            putJsonObject("config") {
                                putJsonArray("postgres_changes") { TABLES.forEach { t -> addJsonObject { put("event", "*"); put("schema", "public"); put("table", t) } } }
                            }
                            put("access_token", s.accessToken)
                        }
                    }.toString())
                    heartbeat = scope.launch {
                        var ref = 2
                        while (true) { delay(25_000); ws.send("""{"topic":"phoenix","event":"heartbeat","payload":{},"ref":"${ref++}"}""") }
                    }
                }

                override fun onMessage(ws: WebSocket, text: String) {
                    if (!text.contains("\"postgres_changes\"")) return
                    pending?.cancel()
                    pending = scope.launch { delay(800); runCatching { repo.sync(); repo.refreshSurfaces() } }
                }

                override fun onFailure(ws: WebSocket, t: Throwable, response: Response?) = reconnect(ctx)
                override fun onClosed(ws: WebSocket, code: Int, reason: String) = reconnect(ctx)
            })
        }
    }

    private fun reconnect(ctx: Context) {
        heartbeat?.cancel(); socket = null
        if (wanted) scope.launch { delay(10_000); if (wanted) start(ctx) }
    }

    fun stop() {
        wanted = false
        heartbeat?.cancel()
        socket?.close(1000, "background"); socket = null
    }
}
