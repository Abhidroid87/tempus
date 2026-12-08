/*
 * Event handling adapted from Mindful's MindfulAccessibilityService (GPL-2.0,
 * https://github.com/akaMrNagar/Mindful): same event types, root-window lookup, background
 * executor and throttled "go back + toast"; restrictions come from Tempus's FocusPolicy instead.
 */
package app.tempus.blocker

import android.accessibilityservice.AccessibilityService
import android.content.Intent
import android.view.accessibility.AccessibilityEvent
import android.widget.Toast
import app.tempus.data.Settings
import java.util.concurrent.Executors

class BlockerService : AccessibilityService() {
    private val executor = Executors.newSingleThreadExecutor()
    private lateinit var policy: FocusPolicy
    private var lastAction = 0L
    private val browsers = mutableSetOf<String>()

    override fun onServiceConnected() {
        policy = FocusPolicy(Settings(this))
        // Every app that can open a web page is treated as a browser (Mindful's approach).
        val probe = Intent(Intent.ACTION_VIEW, android.net.Uri.parse("https://example.com"))
        packageManager.queryIntentActivities(probe, 0).forEach { browsers += it.activityInfo.packageName }
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent) {
        if (event.eventType !in DESIRED || executor.isShutdown) return
        val pkg = event.packageName?.toString() ?: return
        if (pkg == packageName) return // never block Tempus itself
        executor.submit {
            try {
                val app = policy.forApp(pkg)
                if (app.block) return@submit goHome(app.message)
                val node = (if (pkg == ShortsBlocker.REDDIT) event.source else rootInActiveWindow ?: event.source) ?: return@submit
                if (ShortsBlocker.isShortsApp(pkg) && ShortsBlocker.isShortsOpen(pkg, node)) {
                    val d = policy.forShorts()
                    if (d.block) goBack(d.message)
                } else if (pkg in browsers) {
                    val url = ShortsBlocker.browserUrl(node, pkg)
                    if (url.isNotBlank() && ShortsBlocker.isShortsUrl(url)) {
                        val d = policy.forShorts()
                        if (d.block) goBack(d.message)
                    }
                }
            } catch (_: Exception) {
                // A bad node tree must never crash the service.
            }
        }
    }

    private fun goHome(msg: String) = act(GLOBAL_ACTION_HOME, msg)
    private fun goBack(msg: String) = act(GLOBAL_ACTION_BACK, msg)

    private fun act(action: Int, msg: String) {
        val now = System.currentTimeMillis()
        if (now - lastAction < 1000) return // throttle, as Mindful does
        lastAction = now
        android.os.Handler(mainLooper).post {
            performGlobalAction(action)
            Toast.makeText(this, msg, Toast.LENGTH_LONG).show()
        }
    }

    override fun onInterrupt() {}

    override fun onDestroy() {
        executor.shutdownNow()
        super.onDestroy()
    }

    companion object {
        private val DESIRED = setOf(
            AccessibilityEvent.TYPE_WINDOWS_CHANGED,
            AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED,
            AccessibilityEvent.TYPE_VIEW_SCROLLED,
        )
    }
}
