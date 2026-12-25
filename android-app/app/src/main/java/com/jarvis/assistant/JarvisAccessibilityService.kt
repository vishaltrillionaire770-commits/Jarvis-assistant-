package com.jarvis.assistant

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.GestureDescription
import android.graphics.Path
import android.graphics.Rect
import android.os.Bundle
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo
import org.json.JSONArray
import org.json.JSONObject

/**
 * This is what actually lets JARVIS control the phone: an Android
 * AccessibilityService, which is the only Android API that can read what's
 * on screen and tap/type/scroll on the user's behalf system-wide (outside
 * your own app). It is off by default -- the user must turn it on once in
 * Settings > Accessibility (MainActivity provides a shortcut button for
 * that), which is how Android intentionally gates this level of access.
 *
 * Design: this service does NOT act on its own. It holds no AI, makes no
 * decisions, and runs no background automation loop. It only exposes
 * synchronous read/act primitives (`dumpScreen`, `tapText`, `tapAt`,
 * `swipe`, `typeIntoFocused`, `back`, `home`) that MainActivity's JS
 * bridge calls one at a time, each one a single, bounded, already-decided
 * action -- the decision of *what* to tap and *why* is made by Gemini in
 * the chat UI, turn by turn, with the result always reported back to the
 * user in the chat. There's no code path that taps around on its own.
 */
class JarvisAccessibilityService : AccessibilityService() {

    companion object {
        var instance: JarvisAccessibilityService? = null
            private set
    }

    override fun onServiceConnected() {
        super.onServiceConnected()
        instance = this
    }

    override fun onDestroy() {
        super.onDestroy()
        if (instance === this) instance = null
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        // Intentionally empty: we read the screen on demand (dumpScreen),
        // not reactively on every event. Keeps this service inert until
        // JARVIS's chat UI explicitly asks it to do something.
    }

    override fun onInterrupt() {}

    // ---------------------------------------------------------------
    // Reading the screen
    // ---------------------------------------------------------------

    /** Returns a JSON array of the visible, interactive elements currently
     * on screen (clickable, editable or checkable), each with its label
     * and center point, e.g.:
     * [{"text":"Like","clickable":true,"editable":false,"checked":false,"x":540,"y":1820}, ...]
     * Gemini reads this to decide what to tap next. */
    fun dumpScreen(): String {
        val root = rootInActiveWindow ?: return JSONArray().toString()
        val out = JSONArray()
        collect(root, out, depth = 0)
        return out.toString()
    }

    private fun collect(node: AccessibilityNodeInfo, out: JSONArray, depth: Int) {
        if (depth > 60 || out.length() >= 200) return
        val text = node.text?.toString()?.trim()
        val desc = node.contentDescription?.toString()?.trim()
        val label = if (!text.isNullOrEmpty()) text else desc
        if (!label.isNullOrEmpty() && (node.isClickable || node.isEditable || node.isCheckable)) {
            val bounds = Rect()
            node.getBoundsInScreen(bounds)
            if (!bounds.isEmpty) {
                out.put(
                    JSONObject()
                        .put("text", label.take(80))
                        .put("clickable", node.isClickable)
                        .put("editable", node.isEditable)
                        .put("checked", node.isChecked)
                        .put("x", bounds.centerX())
                        .put("y", bounds.centerY())
                )
            }
        }
        for (i in 0 until node.childCount) {
            val child = node.getChild(i) ?: continue
            collect(child, out, depth + 1)
            child.recycle()
        }
    }

    // ---------------------------------------------------------------
    // Acting on the screen
    // ---------------------------------------------------------------

    fun tapText(target: String): Boolean {
        val root = rootInActiveWindow ?: return false
        val needle = target.trim().lowercase()
        if (needle.isEmpty()) return false
        val node = findByText(root, needle) ?: return false
        return clickNodeOrAncestorOrGesture(node)
    }

    private fun findByText(node: AccessibilityNodeInfo, needle: String, depth: Int = 0): AccessibilityNodeInfo? {
        if (depth > 60) return null
        val text = node.text?.toString()?.lowercase()
        val desc = node.contentDescription?.toString()?.lowercase()
        if ((!text.isNullOrEmpty() && (text.contains(needle) || needle.contains(text))) ||
            (!desc.isNullOrEmpty() && (desc.contains(needle) || needle.contains(desc)))
        ) {
            return node
        }
        for (i in 0 until node.childCount) {
            val child = node.getChild(i) ?: continue
            val found = findByText(child, needle, depth + 1)
            if (found != null) return found
        }
        return null
    }

    private fun clickNodeOrAncestorOrGesture(start: AccessibilityNodeInfo): Boolean {
        var node: AccessibilityNodeInfo? = start
        var hops = 0
        while (node != null && hops < 8) {
            if (node.isClickable) {
                return node.performAction(AccessibilityNodeInfo.ACTION_CLICK)
            }
            node = node.parent
            hops++
        }
        val bounds = Rect()
        start.getBoundsInScreen(bounds)
        if (bounds.isEmpty) return false
        return tapAt(bounds.centerX(), bounds.centerY())
    }

    fun tapAt(x: Int, y: Int): Boolean {
        val path = Path().apply { moveTo(x.toFloat(), y.toFloat()) }
        val gesture = GestureDescription.Builder()
            .addStroke(GestureDescription.StrokeDescription(path, 0, 80))
            .build()
        return dispatchGesture(gesture, null, null)
    }

    fun swipe(direction: String): Boolean {
        val dm = resources.displayMetrics
        val w = dm.widthPixels
        val h = dm.heightPixels
        val path = Path()
        when (direction.trim().lowercase()) {
            "up" -> { path.moveTo(w / 2f, h * 0.75f); path.lineTo(w / 2f, h * 0.25f) }
            "down" -> { path.moveTo(w / 2f, h * 0.25f); path.lineTo(w / 2f, h * 0.75f) }
            "left" -> { path.moveTo(w * 0.8f, h / 2f); path.lineTo(w * 0.2f, h / 2f) }
            "right" -> { path.moveTo(w * 0.2f, h / 2f); path.lineTo(w * 0.8f, h / 2f) }
            else -> return false
        }
        val gesture = GestureDescription.Builder()
            .addStroke(GestureDescription.StrokeDescription(path, 0, 250))
            .build()
        return dispatchGesture(gesture, null, null)
    }

    fun typeIntoFocused(text: String): Boolean {
        val root = rootInActiveWindow ?: return false
        val focused = root.findFocus(AccessibilityNodeInfo.FOCUS_INPUT) ?: return false
        val args = Bundle()
        args.putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, text)
        return focused.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, args)
    }

    fun back(): Boolean = performGlobalAction(GLOBAL_ACTION_BACK)
    fun home(): Boolean = performGlobalAction(GLOBAL_ACTION_HOME)
}
