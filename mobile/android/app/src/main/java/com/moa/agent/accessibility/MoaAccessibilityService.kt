package com.moa.agent.accessibility

import android.accessibilityservice.AccessibilityService
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo
import com.moa.agent.security.MoaSecurity

class MoaAccessibilityService : AccessibilityService() {

    companion object {
        @Volatile
        var latestScreenSnapshot: String = ""
        @Volatile
        var latestPackageName: String = ""
        @Volatile
        var injectionWarnings: List<String> = emptyList()
        @Volatile
        var isServiceRunning: Boolean = false
    }

    override fun onServiceConnected() {
        super.onServiceConnected()
        isServiceRunning = true
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        val root = rootInActiveWindow ?: return
        latestPackageName = event?.packageName?.toString() ?: latestPackageName
        val collected = StringBuilder()
        collectNodeText(root, collected, 0)
        val (safeText, warnings) = MoaSecurity.sanitizeScreenText(collected.toString())
        latestScreenSnapshot = safeText.take(3000)
        injectionWarnings = warnings
    }

    private fun collectNodeText(node: AccessibilityNodeInfo?, sb: StringBuilder, depth: Int) {
        if (node == null || depth > 10 || sb.length > 3500) return
        val txt = node.text?.toString()?.trim()
        val desc = node.contentDescription?.toString()?.trim()
        if (!txt.isNullOrEmpty()) sb.append(txt).append('\n')
        else if (!desc.isNullOrEmpty()) sb.append(desc).append('\n')
        for (i in 0 until node.childCount) {
            collectNodeText(node.getChild(i), sb, depth + 1)
        }
    }

    override fun onInterrupt() {
        isServiceRunning = false
    }

    override fun onDestroy() {
        isServiceRunning = false
        super.onDestroy()
    }
}
