package com.jarvis.assistant

import android.Manifest
import android.annotation.SuppressLint
import android.app.ActivityManager
import android.content.Intent
import android.content.pm.PackageManager
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.net.Uri
import android.os.BatteryManager
import android.os.Bundle
import android.os.StatFs
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import android.view.Menu
import android.view.MenuItem
import android.view.View
import android.webkit.JavascriptInterface
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat
import androidx.webkit.WebViewAssetLoader
import org.json.JSONArray
import org.json.JSONObject
import java.util.Locale

/**
 * JARVIS, fully standalone: no backend/server, no LAN address to type in.
 * The entire app is: this activity + a local HTML/JS/CSS chat UI bundled
 * in assets/, which talks directly to the Gemini API over HTTPS using a
 * key you paste in once. A thin Kotlin<->JS bridge (`Native`, below) gives
 * the chat page real on-device capabilities: launching/uninstalling apps,
 * opening URLs, battery/storage/RAM/network status, screen reading and
 * tapping/typing/scrolling (via JarvisAccessibilityService), its own
 * speaking voice (TextToSpeech) and listening ear (SpeechRecognizer) --
 * no server required for any of it.
 */
class MainActivity : AppCompatActivity() {

    private lateinit var prefs: android.content.SharedPreferences
    private lateinit var setupLayout: LinearLayout
    private lateinit var apiKeyInput: EditText
    private lateinit var connectButton: Button
    private lateinit var accessibilityButton: Button
    private lateinit var webView: WebView

    private lateinit var permissionsScroll: android.widget.ScrollView
    private lateinit var micPermButton: Button
    private lateinit var micPermStatus: android.widget.TextView
    private lateinit var a11yPermButton: Button
    private lateinit var a11yPermStatus: android.widget.TextView
    private lateinit var permContinueButton: Button

    private var tts: TextToSpeech? = null
    private var speechRecognizer: SpeechRecognizer? = null

    // Continuous "Hey JARVIS" wake-word listening -- a second, separate
    // SpeechRecognizer from the one-shot `startListening()` used for an
    // actual command, so the two never collide.
    private var wakeWordRecognizer: SpeechRecognizer? = null
    private var wakeWordWanted = false
    private var wakeWordPaused = false

    companion object {
        private const val PREFS_NAME = "jarvis_prefs"
        private const val KEY_API_KEY = "gemini_api_key"
        private const val KEY_ONBOARDED = "onboarded"
        private const val MIC_PERMISSION_REQUEST_CODE = 42
        private const val UTTERANCE_ID = "jarvis_utterance"
    }

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)

        prefs = getSharedPreferences(PREFS_NAME, MODE_PRIVATE)
        setupLayout = findViewById(R.id.setupLayout)
        apiKeyInput = findViewById(R.id.apiKeyInput)
        connectButton = findViewById(R.id.connectButton)
        accessibilityButton = findViewById(R.id.accessibilityButton)
        webView = findViewById(R.id.webView)

        permissionsScroll = findViewById(R.id.permissionsScroll)
        micPermButton = findViewById(R.id.micPermButton)
        micPermStatus = findViewById(R.id.micPermStatus)
        a11yPermButton = findViewById(R.id.a11yPermButton)
        a11yPermStatus = findViewById(R.id.a11yPermStatus)
        permContinueButton = findViewById(R.id.permContinueButton)

        // Tuned to sound closer to the original JARVIS voice: a touch
        // deeper and slower than default TTS, not a flat robotic read.
        tts = TextToSpeech(this) { status ->
            if (status == TextToSpeech.SUCCESS) {
                val preferred = tts?.voices?.firstOrNull {
                    it.locale.language == "en" && (it.locale.country == "GB" || it.locale.country == "AU")
                }
                if (preferred != null) tts?.voice = preferred else tts?.language = Locale.US
                tts?.setPitch(0.85f)
                tts?.setSpeechRate(0.92f)
                tts?.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
                    override fun onStart(utteranceId: String?) {}
                    override fun onDone(utteranceId: String?) {
                        webView.post { webView.evaluateJavascript("window.onSpeakDone && window.onSpeakDone()", null) }
                    }
                    @Deprecated("Deprecated in Java")
                    override fun onError(utteranceId: String?) {
                        webView.post { webView.evaluateJavascript("window.onSpeakDone && window.onSpeakDone()", null) }
                    }
                })
            }
        }

        micPermButton.setOnClickListener {
            if (ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
                micPermStatus.text = getString(R.string.perm_step1_done)
            } else {
                ActivityCompat.requestPermissions(this, arrayOf(Manifest.permission.RECORD_AUDIO), MIC_PERMISSION_REQUEST_CODE)
            }
        }
        a11yPermButton.setOnClickListener {
            startActivity(
                Intent(android.provider.Settings.ACTION_ACCESSIBILITY_SETTINGS)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            )
        }
        permContinueButton.setOnClickListener {
            prefs.edit().putBoolean(KEY_ONBOARDED, true).apply()
            showChatScreen()
        }

        val assetLoader = WebViewAssetLoader.Builder()
            .addPathHandler("/assets/", WebViewAssetLoader.AssetsPathHandler(this))
            .build()

        webView.settings.javaScriptEnabled = true
        webView.settings.domStorageEnabled = true
        webView.addJavascriptInterface(NativeBridge(), "Native")
        webView.webViewClient = object : WebViewClient() {
            override fun shouldInterceptRequest(
                view: WebView,
                request: WebResourceRequest
            ): WebResourceResponse? = assetLoader.shouldInterceptRequest(request.url)
        }

        connectButton.setOnClickListener { onConnectClicked() }
        accessibilityButton.setOnClickListener {
            startActivity(
                Intent(android.provider.Settings.ACTION_ACCESSIBILITY_SETTINGS)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            )
        }

        val savedKey = prefs.getString(KEY_API_KEY, null)
        when {
            savedKey.isNullOrBlank() -> showSetupScreen()
            !prefs.getBoolean(KEY_ONBOARDED, false) -> showPermissionsScreen()
            else -> showChatScreen()
        }
    }

    override fun onResume() {
        super.onResume()
        if (permissionsScroll.visibility == View.VISIBLE) refreshPermissionStatuses()
    }

    override fun onDestroy() {
        tts?.stop()
        tts?.shutdown()
        speechRecognizer?.destroy()
        wakeWordRecognizer?.destroy()
        super.onDestroy()
    }

    private fun showSetupScreen() {
        setupLayout.visibility = View.VISIBLE
        permissionsScroll.visibility = View.GONE
        webView.visibility = View.GONE
    }

    private fun showPermissionsScreen() {
        setupLayout.visibility = View.GONE
        permissionsScroll.visibility = View.VISIBLE
        webView.visibility = View.GONE
        refreshPermissionStatuses()
    }

    private fun refreshPermissionStatuses() {
        val micGranted = ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
        micPermStatus.text = if (micGranted) getString(R.string.perm_step1_done) else ""
        a11yPermStatus.text = if (JarvisAccessibilityService.instance != null) getString(R.string.perm_step2_done) else ""
    }

    private fun showChatScreen() {
        setupLayout.visibility = View.GONE
        permissionsScroll.visibility = View.GONE
        webView.visibility = View.VISIBLE
        if (webView.url == null) {
            webView.loadUrl("https://appassets.androidplatform.net/assets/index.html")
        } else {
            webView.evaluateJavascript("window.jarvisResumeWakeWord && window.jarvisResumeWakeWord()", null)
        }
    }

    private fun onConnectClicked() {
        val key = apiKeyInput.text.toString().trim()
        if (key.isEmpty()) {
            Toast.makeText(this, getString(R.string.setup_hint), Toast.LENGTH_SHORT).show()
            return
        }
        prefs.edit().putString(KEY_API_KEY, key).apply()
        if (prefs.getBoolean(KEY_ONBOARDED, false)) showChatScreen() else showPermissionsScreen()
    }

    override fun onCreateOptionsMenu(menu: Menu): Boolean {
        menuInflater.inflate(R.menu.main_menu, menu)
        return true
    }

    override fun onOptionsItemSelected(item: MenuItem): Boolean {
        return when (item.itemId) {
            R.id.action_clear_chat -> {
                webView.evaluateJavascript("window.jarvisClearChat && window.jarvisClearChat()", null)
                true
            }
            R.id.action_change_key -> {
                prefs.edit().remove(KEY_API_KEY).apply()
                apiKeyInput.setText("")
                showSetupScreen()
                true
            }
            R.id.action_toggle_voice -> {
                webView.evaluateJavascript("window.jarvisToggleSpeak && window.jarvisToggleSpeak()") { result ->
                    val nowOn = result == "true"
                    Toast.makeText(
                        this,
                        if (nowOn) "JARVIS voice: on" else "JARVIS voice: off",
                        Toast.LENGTH_SHORT
                    ).show()
                }
                true
            }
            R.id.action_permissions -> {
                wakeWordWanted = false
                wakeWordRecognizer?.cancel()
                showPermissionsScreen()
                true
            }
            else -> super.onOptionsItemSelected(item)
        }
    }

    override fun onBackPressed() {
        // Nothing to navigate "back" through inside a single-page chat UI.
        super.onBackPressed()
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode == MIC_PERMISSION_REQUEST_CODE) {
            val granted = grantResults.isNotEmpty() && grantResults[0] == PackageManager.PERMISSION_GRANTED
            if (permissionsScroll.visibility == View.VISIBLE) {
                micPermStatus.text = if (granted) getString(R.string.perm_step1_done) else ""
            }
            webView.post {
                webView.evaluateJavascript(
                    "window.onVoicePermission && window.onVoicePermission(${granted})",
                    null
                )
            }
        }
    }

    /** JS calls these as `Native.xxx(...)`. Synchronous calls return a plain
     * string (JSON where structured data is needed); voice recognition is
     * the one async operation, delivered back via a JS callback since it
     * can't return a result the moment the call is made. */
    inner class NativeBridge {

        @JavascriptInterface
        fun getApiKey(): String = prefs.getString(KEY_API_KEY, "") ?: ""

        // ---- Apps ----

        @JavascriptInterface
        fun openApp(queryName: String): String {
            val match = findApp(queryName) ?: return result(false, "No installed app found matching \"$queryName\".")
            val (label, packageName) = match
            val launchIntent = packageManager.getLaunchIntentForPackage(packageName)
            return if (launchIntent != null) {
                startActivity(launchIntent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                result(true, "Opened $label.")
            } else {
                result(false, "$label is installed but has no launchable screen.")
            }
        }

        @JavascriptInterface
        fun uninstallApp(queryName: String): String {
            val match = findApp(queryName) ?: return result(false, "No installed app found matching \"$queryName\".")
            val (label, packageName) = match
            return try {
                startActivity(
                    Intent(Intent.ACTION_DELETE, Uri.parse("package:$packageName"))
                        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                )
                result(true, "Opened the system uninstall confirmation for $label -- the user needs to confirm it.")
            } catch (e: Exception) {
                result(false, "Could not start uninstall for $label: ${e.message}")
            }
        }

        @JavascriptInterface
        fun listInstalledApps(): String {
            val pm = packageManager
            val labels = pm.getInstalledApplications(PackageManager.ApplicationInfoFlags.of(0))
                .filter { pm.getLaunchIntentForPackage(it.packageName) != null }
                .map { pm.getApplicationLabel(it).toString() }
                .sorted()
                .take(300)
            return result(true, JSONArray(labels).toString())
        }

        private fun findApp(queryName: String): Pair<String, String>? {
            val pm = packageManager
            val query = queryName.trim().lowercase()
            return pm.getInstalledApplications(PackageManager.ApplicationInfoFlags.of(0))
                .mapNotNull { info ->
                    if (pm.getLaunchIntentForPackage(info.packageName) == null) null
                    else pm.getApplicationLabel(info).toString() to info.packageName
                }
                .firstOrNull { (label, _) -> label.lowercase().contains(query) || query.contains(label.lowercase()) }
        }

        @JavascriptInterface
        fun openUrl(url: String): String {
            return try {
                val fixed = if (url.startsWith("http://") || url.startsWith("https://")) url else "https://$url"
                startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(fixed)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                result(true, "Opened $fixed.")
            } catch (e: Exception) {
                result(false, "Could not open that link: ${e.message}")
            }
        }

        @JavascriptInterface
        fun openSettingsPanel(panel: String): String {
            // Android has not allowed silently flipping Wi-Fi/Bluetooth from
            // a normal app since API 29 -- this opens the real quick-settings
            // panel for the user to flip it themselves, which is the honest
            // amount of control a non-system app actually has here.
            val action = when (panel.trim().lowercase()) {
                "wifi" -> android.provider.Settings.Panel.ACTION_WIFI
                "internet" -> android.provider.Settings.Panel.ACTION_INTERNET_CONNECTIVITY
                "nfc" -> android.provider.Settings.Panel.ACTION_NFC
                "volume" -> android.provider.Settings.Panel.ACTION_VOLUME
                else -> return result(false, "Unknown settings panel \"$panel\" (try wifi, internet, nfc, volume).")
            }
            return try {
                startActivity(Intent(action).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                result(true, "Opened the $panel quick-settings panel -- the user can flip it there.")
            } catch (e: Exception) {
                result(false, "Could not open that settings panel: ${e.message}")
            }
        }

        // ---- Device status ----

        @JavascriptInterface
        fun batteryInfo(): String {
            val bm = getSystemService(BATTERY_SERVICE) as BatteryManager
            val pct = bm.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY)
            val charging = bm.isCharging
            return result(true, JSONObject().put("percent", pct).put("charging", charging).toString())
        }

        @JavascriptInterface
        fun storageInfo(): String {
            val stat = StatFs(filesDir.path)
            val totalGb = stat.totalBytes / (1024.0 * 1024.0 * 1024.0)
            val freeGb = stat.availableBytes / (1024.0 * 1024.0 * 1024.0)
            val json = JSONObject()
                .put("total_gb", String.format("%.1f", totalGb).toDouble())
                .put("free_gb", String.format("%.1f", freeGb).toDouble())
            return result(true, json.toString())
        }

        @JavascriptInterface
        fun ramInfo(): String {
            val am = getSystemService(ACTIVITY_SERVICE) as ActivityManager
            val info = ActivityManager.MemoryInfo()
            am.getMemoryInfo(info)
            val json = JSONObject()
                .put("total_gb", String.format("%.1f", info.totalMem / (1024.0 * 1024.0 * 1024.0)).toDouble())
                .put("available_gb", String.format("%.1f", info.availMem / (1024.0 * 1024.0 * 1024.0)).toDouble())
                .put("low_memory", info.lowMemory)
            return result(true, json.toString())
        }

        @JavascriptInterface
        fun networkInfo(): String {
            val cm = getSystemService(CONNECTIVITY_SERVICE) as ConnectivityManager
            val caps = cm.getNetworkCapabilities(cm.activeNetwork)
            val type = when {
                caps == null -> "none"
                caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) -> "wifi"
                caps.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR) -> "cellular"
                caps.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET) -> "ethernet"
                else -> "other"
            }
            val json = JSONObject().put("connected", caps != null).put("type", type)
            return result(true, json.toString())
        }

        @JavascriptInterface
        fun setAlarm(hour: Int, minute: Int): String {
            return try {
                val intent = Intent(android.provider.AlarmClock.ACTION_SET_ALARM).apply {
                    putExtra(android.provider.AlarmClock.EXTRA_HOUR, hour)
                    putExtra(android.provider.AlarmClock.EXTRA_MINUTES, minute)
                    addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                }
                startActivity(intent)
                result(true, "Opened the clock app to confirm an alarm for %02d:%02d.".format(hour, minute))
            } catch (e: Exception) {
                result(false, "Could not set an alarm: ${e.message}")
            }
        }

        @JavascriptInterface
        fun setTimer(minutes: Int): String {
            return try {
                val intent = Intent(android.provider.AlarmClock.ACTION_SET_TIMER).apply {
                    putExtra(android.provider.AlarmClock.EXTRA_LENGTH, minutes * 60)
                    putExtra(android.provider.AlarmClock.EXTRA_SKIP_UI, false)
                    addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                }
                startActivity(intent)
                result(true, "Opened the clock app to confirm a $minutes minute timer.")
            } catch (e: Exception) {
                result(false, "Could not set a timer: ${e.message}")
            }
        }

        @JavascriptInterface
        fun vibrate(ms: Int) {
            @Suppress("DEPRECATION")
            val vibrator = getSystemService(VIBRATOR_SERVICE) as? android.os.Vibrator ?: return
            vibrator.vibrate(android.os.VibrationEffect.createOneShot(ms.toLong().coerceIn(10, 2000), android.os.VibrationEffect.DEFAULT_AMPLITUDE))
        }

        // ---- Voice: JARVIS speaking (TextToSpeech) and listening (SpeechRecognizer) ----

        @JavascriptInterface
        fun speak(text: String) {
            runOnUiThread {
                val params = Bundle().apply { putString(TextToSpeech.Engine.KEY_PARAM_UTTERANCE_ID, UTTERANCE_ID) }
                tts?.speak(text, TextToSpeech.QUEUE_FLUSH, params, UTTERANCE_ID)
            }
        }

        @JavascriptInterface
        fun stopSpeaking() {
            runOnUiThread { tts?.stop() }
        }

        // ---- Wake word: continuous "Hey JARVIS" / "JARVIS" listening in
        // the background, separate from the one-shot startListening() used
        // once a conversation turn is actually underway. ----

        @JavascriptInterface
        fun startWakeWordListening() {
            runOnUiThread {
                wakeWordWanted = true
                wakeWordPaused = false
                if (ContextCompat.checkSelfPermission(this@MainActivity, Manifest.permission.RECORD_AUDIO)
                    != PackageManager.PERMISSION_GRANTED
                ) {
                    callJs("onVoiceError", "Microphone permission is off, so JARVIS can't listen for \"Hey JARVIS\".")
                    return@runOnUiThread
                }
                listenForWakeWordOnce()
            }
        }

        @JavascriptInterface
        fun stopWakeWordListening() {
            wakeWordWanted = false
            runOnUiThread { wakeWordRecognizer?.cancel() }
        }

        @JavascriptInterface
        fun pauseWakeWordListening() {
            wakeWordPaused = true
            runOnUiThread { wakeWordRecognizer?.cancel() }
        }

        @JavascriptInterface
        fun resumeWakeWordListening() {
            wakeWordPaused = false
            if (wakeWordWanted) runOnUiThread { listenForWakeWordOnce() }
        }

        private fun listenForWakeWordOnce() {
            if (!wakeWordWanted || wakeWordPaused) return
            if (!SpeechRecognizer.isRecognitionAvailable(this@MainActivity)) return
            if (wakeWordRecognizer == null) {
                wakeWordRecognizer = SpeechRecognizer.createSpeechRecognizer(this@MainActivity)
            }
            wakeWordRecognizer?.setRecognitionListener(object : RecognitionListener {
                override fun onResults(results: Bundle) {
                    val matches = results.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)
                    val heard = matches?.firstOrNull()?.lowercase().orEmpty()
                    if (heard.contains("jarvis")) {
                        callJs("onWakeWordDetected", heard)
                    } else {
                        restartWakeWordSoon()
                    }
                }
                override fun onError(error: Int) { restartWakeWordSoon() }
                override fun onReadyForSpeech(params: Bundle?) {}
                override fun onBeginningOfSpeech() {}
                override fun onRmsChanged(rmsdB: Float) {}
                override fun onBufferReceived(buffer: ByteArray?) {}
                override fun onEndOfSpeech() {}
                override fun onPartialResults(partialResults: Bundle?) {}
                override fun onEvent(eventType: Int, params: Bundle?) {}
            })
            val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
                putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                putExtra(RecognizerIntent.EXTRA_LANGUAGE, "en-IN")
                putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, false)
            }
            try {
                wakeWordRecognizer?.startListening(intent)
            } catch (e: Exception) {
                restartWakeWordSoon()
            }
        }

        private fun restartWakeWordSoon() {
            if (!wakeWordWanted || wakeWordPaused) return
            webView.postDelayed({ listenForWakeWordOnce() }, 400)
        }

        /** Starts listening once; the result (or an error) comes back
         * asynchronously via `window.onVoiceResult(text)` /
         * `window.onVoiceError(message)` in app.js, since a JS-callable
         * method can't return something that isn't ready yet. */
        @JavascriptInterface
        fun startListening() {
            runOnUiThread {
                // Never run two recognizers at once -- the wake-word
                // listener yields the mic while an actual command is heard.
                wakeWordPaused = true
                wakeWordRecognizer?.cancel()
                if (ContextCompat.checkSelfPermission(this@MainActivity, Manifest.permission.RECORD_AUDIO)
                    != PackageManager.PERMISSION_GRANTED
                ) {
                    ActivityCompat.requestPermissions(
                        this@MainActivity, arrayOf(Manifest.permission.RECORD_AUDIO), MIC_PERMISSION_REQUEST_CODE
                    )
                    return@runOnUiThread
                }
                if (!SpeechRecognizer.isRecognitionAvailable(this@MainActivity)) {
                    callJs("onVoiceError", "No speech recognizer is available on this device.")
                    return@runOnUiThread
                }
                if (speechRecognizer == null) {
                    speechRecognizer = SpeechRecognizer.createSpeechRecognizer(this@MainActivity)
                }
                speechRecognizer?.setRecognitionListener(object : RecognitionListener {
                    override fun onResults(results: Bundle) {
                        val matches = results.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)
                        val text = matches?.firstOrNull().orEmpty()
                        if (text.isNotBlank()) callJs("onVoiceResult", text)
                        else callJs("onVoiceError", "Didn't catch that -- try again.")
                    }
                    override fun onError(error: Int) {
                        callJs("onVoiceError", "Speech recognition error (code $error).")
                    }
                    override fun onReadyForSpeech(params: Bundle?) {}
                    override fun onBeginningOfSpeech() {}
                    override fun onRmsChanged(rmsdB: Float) {}
                    override fun onBufferReceived(buffer: ByteArray?) {}
                    override fun onEndOfSpeech() {}
                    override fun onPartialResults(partialResults: Bundle?) {}
                    override fun onEvent(eventType: Int, params: Bundle?) {}
                })
                val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
                    putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                    putExtra(RecognizerIntent.EXTRA_LANGUAGE, "en-IN")
                    putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, false)
                }
                speechRecognizer?.startListening(intent)
            }
        }

        @JavascriptInterface
        fun stopListening() {
            runOnUiThread { speechRecognizer?.stopListening() }
        }

        private fun callJs(fn: String, arg: String) {
            webView.post { webView.evaluateJavascript("window.$fn && window.$fn(${JSONObject.quote(arg)})", null) }
        }

        // ---- Screen control, via JarvisAccessibilityService. Every one of
        // these is a no-op (with a clear explanatory message, not a crash)
        // until the user turns the Accessibility service on. ----

        @JavascriptInterface
        fun isAccessibilityEnabled(): Boolean = JarvisAccessibilityService.instance != null

        @JavascriptInterface
        fun openAccessibilitySettings() {
            startActivity(
                Intent(android.provider.Settings.ACTION_ACCESSIBILITY_SETTINGS)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            )
        }

        @JavascriptInterface
        fun getScreenContent(): String {
            val svc = JarvisAccessibilityService.instance
                ?: return result(false, "Accessibility control isn't turned on. Call Native.openAccessibilitySettings() and ask the user to enable JARVIS there.")
            return result(true, svc.dumpScreen())
        }

        @JavascriptInterface
        fun tapText(target: String): String {
            val svc = JarvisAccessibilityService.instance
                ?: return result(false, "Accessibility control isn't turned on.")
            val ok = svc.tapText(target)
            return result(ok, if (ok) "Tapped \"$target\"." else "Couldn't find anything matching \"$target\" on the current screen.")
        }

        @JavascriptInterface
        fun tapAt(x: Int, y: Int): String {
            val svc = JarvisAccessibilityService.instance
                ?: return result(false, "Accessibility control isn't turned on.")
            val ok = svc.tapAt(x, y)
            return result(ok, if (ok) "Tapped at ($x, $y)." else "That tap gesture failed.")
        }

        @JavascriptInterface
        fun swipeScreen(direction: String): String {
            val svc = JarvisAccessibilityService.instance
                ?: return result(false, "Accessibility control isn't turned on.")
            val ok = svc.swipe(direction)
            return result(ok, if (ok) "Swiped $direction." else "Swipe failed (expected up/down/left/right).")
        }

        @JavascriptInterface
        fun typeText(text: String): String {
            val svc = JarvisAccessibilityService.instance
                ?: return result(false, "Accessibility control isn't turned on.")
            val ok = svc.typeIntoFocused(text)
            return result(ok, if (ok) "Typed the text into the focused field." else "No text field is focused right now -- tap one first.")
        }

        @JavascriptInterface
        fun pressBack(): String {
            val svc = JarvisAccessibilityService.instance
                ?: return result(false, "Accessibility control isn't turned on.")
            return result(svc.back(), "Pressed back.")
        }

        @JavascriptInterface
        fun pressHome(): String {
            val svc = JarvisAccessibilityService.instance
                ?: return result(false, "Accessibility control isn't turned on.")
            return result(svc.home(), "Pressed home.")
        }

        private fun result(ok: Boolean, message: String): String =
            JSONObject().put("ok", ok).put("message", message).toString()
    }
}
