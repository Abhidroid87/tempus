package app.tempus.data

import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.long
import kotlinx.serialization.json.put
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException
import java.util.concurrent.TimeUnit

class SupabaseError(val code: Int, msg: String) : IOException(msg)

/**
 * Minimal Supabase client over plain REST: GoTrue password sign-in/refresh + PostgREST select/insert.
 * The phone only ever reads the mirror and inserts into tempus_mobile_outbox; RLS enforces that.
 */
class Supabase(private val s: Settings) {
    private val http = OkHttpClient.Builder().callTimeout(30, TimeUnit.SECONDS).build()
    private val jsonType = "application/json".toMediaType()

    private fun req(path: String, auth: Boolean = true) = Request.Builder().url("${s.supabaseUrl}$path")
        .header("apikey", s.anonKey).apply { if (auth) header("Authorization", "Bearer ${s.accessToken ?: s.anonKey}") }

    private fun call(r: Request): String = http.newCall(r).execute().use { res ->
        val body = res.body?.string().orEmpty()
        if (!res.isSuccessful) throw SupabaseError(res.code, "HTTP ${res.code}: ${body.take(300)}")
        body
    }

    private fun storeSession(body: String) {
        val o = json.parseToJsonElement(body).jsonObject
        s.accessToken = o["access_token"]!!.jsonPrimitive.content
        s.refreshToken = o["refresh_token"]!!.jsonPrimitive.content
        s.tokenExpiresAt = System.currentTimeMillis() + (o["expires_in"]?.jsonPrimitive?.long ?: 3600) * 1000
    }

    fun signIn(email: String, password: String) {
        val body = buildJsonObject { put("email", email); put("password", password) }.toString()
        storeSession(call(req("/auth/v1/token?grant_type=password", auth = false).post(body.toRequestBody(jsonType)).build()))
        s.email = email
    }

    /** Refresh the session a minute before it expires. */
    fun ensureSession() {
        if (s.refreshToken == null) throw SupabaseError(401, "not signed in")
        if (System.currentTimeMillis() < s.tokenExpiresAt - 60_000) return
        val body = buildJsonObject { put("refresh_token", s.refreshToken) }.toString()
        storeSession(call(req("/auth/v1/token?grant_type=refresh_token", auth = false).post(body.toRequestBody(jsonType)).build()))
    }

    fun select(table: String, query: String = "select=*"): List<JsonObject> =
        json.parseToJsonElement(call(req("/rest/v1/$table?$query").get().build())) .let { el ->
            (el as kotlinx.serialization.json.JsonArray).map { it.jsonObject }
        }

    /** Insert one outbox op. The client-made id makes retries idempotent (a duplicate is success). */
    fun enqueue(id: String, op: String, payload: JsonElement, device: String) {
        val body = buildJsonObject { put("id", id); put("op", op); put("device", device); put("payload", payload) }.toString()
        try {
            call(req("/rest/v1/tempus_mobile_outbox").header("Prefer", "return=minimal").post(body.toRequestBody(jsonType)).build())
        } catch (e: SupabaseError) {
            if (e.code != 409) throw e // 409 = already uploaded by an earlier, interrupted attempt
        }
    }
}
