package com.jarvis.assistant

import android.annotation.SuppressLint
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.BatteryManager
import android.os.Bundle
import android.os.StatFs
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
import androidx.webkit.WebViewAssetLoader
import org.json.JSONObject

/**
 * JARVIS, fully standalone: no backend/server, no LAN address to type in.
 * The entire app is: this activity + a local HTML/JS/CSS chat UI bundled
 * in assets/, which talks directly to the Gemini API over HTTPS using a
 * key you paste in once. A thin Kotlin<->JS bridge (`Native`, below) gives
 * the chat page a few REAL on-device capabilities Gemini can trigger --
 * launching an installed app, opening a URL, reading battery/storage,
 * vibrating -- without needing any server at all.
 *
 * assets/ is served through WebViewAssetLoader at a real
 * https://appassets.androidplatform.net/ origin (not file://), so the
 * page's own fetch() calls to Gemini behave exactly like they would on a
 * normal website, and localStorage persists chat history normally.
 */
class MainActivity : AppCompatActivity() {

    private lateinit var prefs: android.content.SharedPreferences
    private lateinit var setupLayout: LinearLayout
    private lateinit var apiKeyInput: EditText
    private lateinit var connectButton: Button
    private lateinit var accessibilityButton: Button
    private lateinit var webView: WebView

    companion object {
        private const val PREFS_NAME = "jarvis_prefs"
        private const val KEY_API_KEY = "gemini_api_key"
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
        if (savedKey.isNullOrBlank()) {
            showSetupScreen()
        } else {
            showChatScreen()
        }
    }

    private fun showSetupScreen() {
        setupLayout.visibility = View.VISIBLE
        webView.visibility = View.GONE
    }

    private fun showChatScreen() {
        setupLayout.visibility = View.GONE
        webView.visibility = View.VISIBLE
        if (webView.url == null) {
            webView.loadUrl("https://appassets.androidplatform.net/assets/index.html")
        }
    }

    private fun onConnectClicked() {
        val key = apiKeyInput.text.toString().trim()
        if (key.isEmpty()) {
            Toast.makeText(this, getString(R.string.setup_hint), Toast.LENGTH_SHORT).show()
            return
        }
        prefs.edit().putString(KEY_API_KEY, key).apply()
        showChatScreen()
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
            else -> super.onOptionsItemSelected(item)
        }
    }

    override fun onBackPressed() {
        // Nothing to navigate "back" through inside a single-page chat UI.
        super.onBackPressed()
    }

    /** JS calls these as `Native.xxx(...)`. Every method is synchronous and
     * returns a plain string (JSON where structured data is needed) so the
     * page's JS can stay simple -- no callback/promise bridging required. */
    inner class NativeBridge {

        @JavascriptInterface
        fun getApiKey(): String = prefs.getString(KEY_API_KEY, "") ?: ""

        @JavascriptInterface
        fun openApp(queryName: String): String {
            val pm = packageManager
            val apps = pm.getInstalledApplications(PackageManager.ApplicationInfoFlags.of(0))
            val query = queryName.trim().lowercase()
            val match = apps
                .mapNotNull { info ->
                    val label = pm.getApplicationLabel(info).toString()
                    if (pm.getLaunchIntentForPackage(info.packageName) == null) null
                    else label to info.packageName
                }
                .firstOrNull { (label, _) -> label.lowercase().contains(query) || query.contains(label.lowercase()) }

            if (match == null) {
                return result(false, "No installed app found matching \"$queryName\".")
            }
            val (label, packageName) = match
            val launchIntent = pm.getLaunchIntentForPackage(packageName)
            return if (launchIntent != null) {
                startActivity(launchIntent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                result(true, "Opened $label.")
            } else {
                result(false, "$label is installed but has no launchable screen.")
            }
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
        fun batteryInfo(): String {
            val bm = getSystemService(BATTERY_SERVICE) as BatteryManager
            val pct = bm.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY)
            val charging = bm.isCharging
            val json = JSONObject().put("percent", pct).put("charging", charging)
            return result(true, json.toString())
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
        fun vibrate(ms: Int) {
            @Suppress("DEPRECATION")
            val vibrator = getSystemService(VIBRATOR_SERVICE) as? android.os.Vibrator ?: return
            vibrator.vibrate(android.os.VibrationEffect.createOneShot(ms.toLong().coerceIn(10, 2000), android.os.VibrationEffect.DEFAULT_AMPLITUDE))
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
