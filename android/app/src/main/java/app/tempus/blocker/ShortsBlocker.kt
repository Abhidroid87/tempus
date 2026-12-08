/*
 * Adapted from Mindful (https://github.com/akaMrNagar/Mindful) by Pawan Nagar,
 * services/accessibility/ShortsPlatformManager.kt and BrowserManager.kt.
 * Licensed under GPL-2.0; this file and the Tempus Android app are therefore GPL-2.0 too.
 *
 * Changes for Tempus: no Flutter/SharedPrefs coupling, no screen-time allowance (short-form
 * content is either allowed by an earned unlock or blocked), no NSFW list, URL extraction kept.
 */
package app.tempus.blocker

import android.view.accessibility.AccessibilityNodeInfo

object ShortsBlocker {
    const val INSTAGRAM = "com.instagram.android"
    const val YOUTUBE = "com.google.android.youtube"
    private const val YOUTUBE_CLIENT_SUFFIX = ".android.youtube"
    const val SNAPCHAT = "com.snapchat.android"
    const val FACEBOOK = "com.facebook.katana"
    const val REDDIT = "com.reddit.frontpage"
    val SHORTS_APPS = setOf(INSTAGRAM, YOUTUBE, SNAPCHAT, FACEBOOK, REDDIT)

    private val instaReelUrls = listOf("instagram.com/reels/", "m.instagram.com/reels/")
    private val ytShortUrls = listOf("youtube.com/shorts/", "m.youtube.com/shorts/")
    private val fbReelUrls = listOf("facebook.com/reel/", "m.facebook.com/reel/")
    private val snapSpotlightUrls = listOf("snapchat.com/spotlight/", "m.snapchat.com/spotlight/", "web.snapchat.com/spotlight/")
    private val fbNodeTexts = listOf("Add a comment", "कमेंट जोड़ें…")

    fun isShortsApp(pkg: String) = pkg in SHORTS_APPS || pkg.contains(YOUTUBE_CLIENT_SUFFIX)

    /** True when the node tree shows a short-form feed (Reels, Shorts, Spotlight). Mindful's view ids. */
    fun isShortsOpen(pkg: String, node: AccessibilityNodeInfo): Boolean {
        val p = if (pkg.contains(YOUTUBE_CLIENT_SUFFIX)) YOUTUBE else pkg
        return when (p) {
            INSTAGRAM -> has(node, "com.instagram.android:id/clips_video_container")
            YOUTUBE -> has(node, "${node.packageName}:id/reel_player_underlay")
            SNAPCHAT -> has(node, "com.snapchat.android:id/spotlight_card_static_thumbnail")
            FACEBOOK -> fbNodeTexts.any { node.findAccessibilityNodeInfosByText(it).isNotEmpty() }
            REDDIT -> node.viewIdResourceName == "feed_vertical_pager"
            else -> false
        }
    }

    fun isShortsUrl(url: String): Boolean =
        listOf(instaReelUrls, ytShortUrls, fbReelUrls, snapSpotlightUrls).any { list -> list.any { url.contains(it) } }

    private val urlBarIds = setOf(
        ":id/url_bar", ":id/mozac_browser_toolbar_url_view", ":id/url", ":id/search", ":id/omnibarTextInput",
        ":id/url_field", ":id/location_bar_edit_text", ":id/addressbarEdit", ":id/bro_omnibar_address_title_text",
    )

    /** Mindful's address-bar reader: works for Chrome, Firefox, DuckDuckGo, Opera and most forks. */
    fun browserUrl(node: AccessibilityNodeInfo, pkg: String): String {
        try {
            if (node.findAccessibilityNodeInfosByViewId("$pkg:id/omnibox_suggestions_dropdown").isNotEmpty()) return ""
            if (node.className == "android.widget.EditText" && !node.text.isNullOrBlank()) return node.text.toString()
            for (id in urlBarIds) {
                val bar = node.findAccessibilityNodeInfosByViewId(pkg + id)
                if (bar.isNotEmpty() && !bar.first().text.isNullOrBlank()) return bar.first().text.toString()
            }
        } catch (_: Exception) {
        }
        return ""
    }

    private fun has(node: AccessibilityNodeInfo, viewId: String) = node.findAccessibilityNodeInfosByViewId(viewId).isNotEmpty()
}
