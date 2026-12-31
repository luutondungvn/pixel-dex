package com.pixeldex.launcher

import android.accessibilityservice.AccessibilityService
import android.view.accessibility.AccessibilityEvent

/**
 * Lightweight accessibility service enabling real system-wide Back, Home, and
 * Recents actions from the Pixel DeX taskbar navigation buttons.
 */
class DexAccessibilityService : AccessibilityService() {

    override fun onServiceConnected() {
        super.onServiceConnected()
        instance = this
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        // Not needed; used solely for global navigation actions.
    }

    override fun onInterrupt() {}

    override fun onDestroy() {
        if (instance === this) instance = null
        super.onDestroy()
    }

    companion object {
        @Volatile
        private var instance: DexAccessibilityService? = null

        fun goBack(): Boolean = instance?.performGlobalAction(GLOBAL_ACTION_BACK) == true
        fun goHome(): Boolean = instance?.performGlobalAction(GLOBAL_ACTION_HOME) == true
        fun openRecents(): Boolean = instance?.performGlobalAction(GLOBAL_ACTION_RECENTS) == true
    }
}
