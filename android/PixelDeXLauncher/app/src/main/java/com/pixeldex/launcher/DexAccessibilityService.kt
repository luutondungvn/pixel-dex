package com.pixeldex.launcher

import android.accessibilityservice.AccessibilityService
import android.graphics.Rect
import android.os.Handler
import android.os.Looper
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityWindowInfo

/**
 * Accessibility service enabling global Back / Home / Recents navigation and
 * interactive window inspection so per-window control bars can be attached to
 * every app opened on the virtual DeX display.
 */
class DexAccessibilityService : AccessibilityService() {

    data class AppWindowInfo(
        val windowId: Int,
        val packageName: String,
        val bounds: Rect,
        val isFocused: Boolean
    )

    private val handler = Handler(Looper.getMainLooper())
    private val syncRunnable = Runnable { syncVisibleWindows() }

    override fun onServiceConnected() {
        super.onServiceConnected()
        instance = this
        requestWindowSync()
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        if (watchedDisplayId <= 0) return
        handler.removeCallbacks(syncRunnable)
        handler.postDelayed(syncRunnable, 60L)
    }

    override fun onInterrupt() {}

    override fun onDestroy() {
        handler.removeCallbacks(syncRunnable)
        if (instance === this) instance = null
        super.onDestroy()
    }

    private fun syncVisibleWindows() {
        val dId = watchedDisplayId
        if (dId <= 0) return

        val displayWindows = try {
            windowsOnAllDisplays.get(dId)
        } catch (_: Throwable) {
            null
        } ?: emptyList()

        var launcherLayer: Int? = null
        val appCandidates = ArrayList<Triple<AccessibilityWindowInfo, String, Rect>>()

        for (w in displayWindows) {
            val rect = Rect()
            try {
                w.getBoundsInScreen(rect)
            } catch (_: Throwable) {
                continue
            }
            val pkg = packageOf(w)
            if (pkg == "com.pixeldex.launcher") {
                val layer = try { w.layer } catch (_: Throwable) { Int.MIN_VALUE }
                if (launcherLayer == null || layer > launcherLayer) launcherLayer = layer
                continue
            }
            if (w.type != AccessibilityWindowInfo.TYPE_APPLICATION) continue
            if (rect.width() < 260 || rect.height() < 180) continue
            if (pkg == null || pkg.isBlank()) continue
            if (pkg == "com.android.systemui" ||
                pkg == "android" ||
                pkg.contains("inputmethod") ||
                pkg.contains("latin") ||
                pkg.contains("gboard") ||
                pkg.contains("honeyboard")
            ) continue
            appCandidates.add(Triple(w, pkg, rect))
        }

        val byPackage = LinkedHashMap<String, AppWindowInfo>()
        for ((w, pkg, rect) in appCandidates) {
            if (launcherLayer != null) {
                val layer = try { w.layer } catch (_: Throwable) { Int.MIN_VALUE }
                if (layer <= launcherLayer) continue
            }
            val area = rect.width() * rect.height()
            val existing = byPackage[pkg]
            if (existing == null) {
                byPackage[pkg] = AppWindowInfo(w.id, pkg, rect, w.isFocused)
            } else {
                val existingArea = existing.bounds.width() * existing.bounds.height()
                if (area > existingArea) {
                    byPackage[pkg] = AppWindowInfo(
                        w.id,
                        pkg,
                        rect,
                        existing.isFocused || w.isFocused
                    )
                } else if (w.isFocused) {
                    byPackage[pkg] = existing.copy(isFocused = true)
                }
            }
        }

        val result = byPackage.values.toList()
        var changed = false
        for (info in result) {
            if (!FreeformLauncher.isRecent(info.packageName)) {
                FreeformLauncher.markRecent(info.packageName)
                changed = true
            }
        }
        if (changed) onAppsUpdated?.invoke()
        // Window bar placement is driven authoritatively by PC ACTION_WINDOWS_SYNC
        // because Android 16's windowsOnAllDisplays omits virtual displays with --no-vd-system-decorations.
    }

    private fun packageOf(w: AccessibilityWindowInfo): String? {
        val root = try { w.root } catch (_: Throwable) { null }
        val pkg = try { root?.packageName?.toString() } catch (_: Throwable) { null }
        try { root?.recycle() } catch (_: Throwable) {}
        return pkg
    }

    companion object {
        @Volatile
        private var instance: DexAccessibilityService? = null

        @Volatile
        var watchedDisplayId: Int = -1

        @Volatile
        var onAppsUpdated: (() -> Unit)? = null

        fun serviceInstance(): DexAccessibilityService? = instance
        fun goBack(): Boolean = instance?.performGlobalAction(GLOBAL_ACTION_BACK) == true
        fun goHome(): Boolean = instance?.performGlobalAction(GLOBAL_ACTION_HOME) == true
        fun openRecents(): Boolean = instance?.performGlobalAction(GLOBAL_ACTION_RECENTS) == true

        fun requestWindowSync() {
            val svc = instance ?: return
            svc.handler.removeCallbacks(svc.syncRunnable)
            svc.handler.postDelayed(svc.syncRunnable, 60L)
        }
    }
}
