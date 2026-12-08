package app.tempus.ui

import android.app.Activity
import android.content.Intent
import android.speech.RecognizerIntent
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import app.tempus.R

/**
 * Speak instead of typing: Android's speech recognizer (Google's on most phones; it may send audio to
 * Google unless offline speech is installed). The words land in the box; you still press Send.
 * Hidden when the phone has no recognizer.
 */
@Composable
fun MicButton(prompt: String = "What do you want to plan?", onText: (String) -> Unit) {
    val ctx = LocalContext.current
    val intent = remember {
        Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
            .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
            .putExtra(RecognizerIntent.EXTRA_PROMPT, prompt)
            .putExtra(RecognizerIntent.EXTRA_PREFER_OFFLINE, true)
    }
    val available = remember { intent.resolveActivity(ctx.packageManager) != null }
    val launcher = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) { r ->
        if (r.resultCode == Activity.RESULT_OK) {
            r.data?.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS)?.firstOrNull()?.let(onText)
        }
    }
    if (!available) return
    IconButton(onClick = { launcher.launch(intent) }) {
        Icon(painterResource(R.drawable.ic_mic), "Speak", tint = MaterialTheme.colorScheme.primary)
    }
}
