package com.jarvis.assistant

import android.Manifest
import android.annotation.SuppressLint
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Bundle
import android.view.Menu
import android.view.MenuItem
import android.view.View
import android.webkit.PermissionRequest
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import androidx.core.app.ActivityCompat
import androidx.swiperefreshlayout.widget.SwipeRefreshLayout

/**
 * A thin, real Android wrapper around the JARVIS web UI (the FastAPI
 * server's /, served from jarvis/web/). It is deliberately simple:
 *
 *  - First launch: ask for the JARVIS server's address (your computer's
 *    LAN IP + port, e.g. http://192.168.1.23:8777) and save it.
 *  - After that: load it in a full-screen WebView with JS/DOM storage
 *    enabled (the UI uses localStorage + fetch + WebSocket), pull-to-
 *    refresh, a top progress bar, and the hardware back button navigating
 *    WebView history before exiting the app.
 *  - Grants the mic permission the page asks for via getUserMedia, for
 *    forward-compatibility -- note that Android's system WebView does
 *    NOT implement the SpeechRecognition API the web UI's mic button
 *    actually uses (window.webkitSpeechRecognition is undefined inside
 *    WebView, even though it works in the Chrome app). That's a platform
 *    limitation, not a bug in this wrapper or the web UI: say so plainly
 *    in the UI (see error handling below) rather than silently failing.
 */
class MainActivity : AppCompatActivity() {

    private lateinit var prefs: android.content.SharedPreferences
    private lateinit var setupLayout: LinearLayout
    private lateinit var serverUrlInput: EditText
    private lateinit var connectButton: Button
    private lateinit var swipeRefresh: SwipeRefreshLayout
    private lateinit var webView: WebView
    private lateinit var progressBar: ProgressBar

    companion object {
        private const val PREFS_NAME = "jarvis_prefs"
        private const val KEY_SERVER_URL = "server_url"
        private const val MIC_PERMISSION_REQUEST_CODE = 42
    }

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)

        prefs = getSharedPreferences(PREFS_NAME, MODE_PRIVATE)
        setupLayout = findViewById(R.id.setupLayout)
        serverUrlInput = findViewById(R.id.serverUrlInput)
        connectButton = findViewById(R.id.connectButton)
        swipeRefresh = findViewById(R.id.swipeRefresh)
        webView = findViewById(R.id.webView)
        progressBar = findViewById(R.id.progressBar)

        configureWebView()

        connectButton.setOnClickListener { onConnectClicked() }

        val savedUrl = prefs.getString(KEY_SERVER_URL, null)
        if (savedUrl.isNullOrBlank()) {
            showSetupScreen()
        } else {
            showWebViewScreen(savedUrl)
        }
    }

    private fun configureWebView() {
        webView.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true // the web UI uses localStorage for api base/key
            mediaPlaybackRequiresUserGesture = false
            cacheMode = android.webkit.WebSettings.LOAD_DEFAULT
        }

        webView.webViewClient = object : WebViewClient() {
            override fun onPageFinished(view: WebView, url: String) {
                swipeRefresh.isRefreshing = false
                progressBar.visibility = View.GONE
            }

            override fun onReceivedError(
                view: WebView,
                request: WebResourceRequest,
                error: WebResourceError
            ) {
                super.onReceivedError(view, request, error)
                if (request.isForMainFrame) {
                    swipeRefresh.isRefreshing = false
                    progressBar.visibility = View.GONE
                    val base = prefs.getString(KEY_SERVER_URL, "") ?: ""
                    Toast.makeText(
                        this@MainActivity,
                        getString(R.string.error_cannot_reach, base),
                        Toast.LENGTH_LONG
                    ).show()
                }
            }
        }

        webView.webChromeClient = object : WebChromeClient() {
            override fun onProgressChanged(view: WebView, newProgress: Int) {
                progressBar.visibility = if (newProgress >= 100) View.GONE else View.VISIBLE
                progressBar.progress = newProgress
            }

            // The page may ask for mic access (getUserMedia). We forward
            // that to Android's runtime permission system and grant the
            // resources once allowed. See the class doc for why this
            // alone doesn't make the mic BUTTON in the UI work on WebView.
            override fun onPermissionRequest(request: PermissionRequest) {
                runOnUiThread {
                    val needsAudio = request.resources.contains(PermissionRequest.RESOURCE_AUDIO_CAPTURE)
                    if (needsAudio && ActivityCompat.checkSelfPermission(
                            this@MainActivity, Manifest.permission.RECORD_AUDIO
                        ) != PackageManager.PERMISSION_GRANTED
                    ) {
                        ActivityCompat.requestPermissions(
                            this@MainActivity,
                            arrayOf(Manifest.permission.RECORD_AUDIO),
                            MIC_PERMISSION_REQUEST_CODE
                        )
                    }
                    request.grant(request.resources)
                }
            }
        }

        swipeRefresh.setOnRefreshListener { webView.reload() }
    }

    private fun showSetupScreen() {
        setupLayout.visibility = View.VISIBLE
        swipeRefresh.visibility = View.GONE
    }

    private fun showWebViewScreen(url: String) {
        setupLayout.visibility = View.GONE
        swipeRefresh.visibility = View.VISIBLE
        progressBar.visibility = View.VISIBLE
        webView.loadUrl(normalizeUrl(url))
    }

    private fun normalizeUrl(raw: String): String {
        val trimmed = raw.trim()
        return if (trimmed.startsWith("http://") || trimmed.startsWith("https://")) {
            trimmed
        } else {
            "http://$trimmed"
        }
    }

    private fun onConnectClicked() {
        val raw = serverUrlInput.text.toString().trim()
        if (raw.isEmpty()) {
            Toast.makeText(this, getString(R.string.setup_hint), Toast.LENGTH_SHORT).show()
            return
        }
        val url = normalizeUrl(raw)
        if (Uri.parse(url).host.isNullOrBlank()) {
            Toast.makeText(this, "That doesn't look like a valid address.", Toast.LENGTH_SHORT).show()
            return
        }
        prefs.edit().putString(KEY_SERVER_URL, url).apply()
        showWebViewScreen(url)
    }

    override fun onCreateOptionsMenu(menu: Menu): Boolean {
        menuInflater.inflate(R.menu.main_menu, menu)
        return true
    }

    override fun onOptionsItemSelected(item: MenuItem): Boolean {
        return when (item.itemId) {
            R.id.action_reload -> {
                webView.reload()
                true
            }
            R.id.action_change_server -> {
                prefs.edit().remove(KEY_SERVER_URL).apply()
                serverUrlInput.setText(prefs.getString(KEY_SERVER_URL, ""))
                showSetupScreen()
                true
            }
            else -> super.onOptionsItemSelected(item)
        }
    }

    override fun onBackPressed() {
        if (swipeRefresh.visibility == View.VISIBLE && webView.canGoBack()) {
            webView.goBack()
        } else {
            super.onBackPressed()
        }
    }
}
