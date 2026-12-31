package com.pixeldex.launcher

import android.app.ActivityOptions
import android.content.Context
import android.content.Intent
import android.graphics.Rect
import android.hardware.display.DisplayManager
import android.os.SystemClock
import android.util.DisplayMetrics
import android.view.Display
import java.util.concurrent.CopyOnWriteArrayList
import kotlin.math.max
import kotlin.math.min

/**
 * Launches apps on a given display, optionally inside a Samsung DeX style
 * freeform (floating) window with cascading bounds, and keeps an MRU list of
 * recently launched packages so the taskbar can show running/recent apps even
 * without UsageStats access.
 */
object FreeformLauncher {

    /** WINDOWING_MODE_FULLSCREEN / FREEFORM (hidden ActivityOptions API, invoked reflectively). */
    private const val WINDOWING_MODE_FULLSCREEN = 1
    private const val WINDOWING_MODE_FREEFORM = 5

    private const val CASCADE_SLOTS = 6
    private const val CASCADE_DX = 40
    private const val CASCADE_DY = 32
    const val WINDOW_BAR_DP = 36
    const val TASKBAR_DP = 56
    const val TASKBAR_CLEARANCE_DP = 68

    /** MRU list of recently launched package names (newest first, max 8). */
    val recentLaunched: MutableList<String> = CopyOnWriteArrayList()

    /** Uptime timestamp of the last app launch initiated through this launcher. */
    @Volatile
    var lastLaunchAt: Long = 0L

    private var cascadeIndex = 0

    fun launch(context: Context, app: AppEntry, displayId: Int, freeform: Boolean) {
        val intent = Intent(Intent.ACTION_MAIN).apply {
            addCategory(Intent.CATEGORY_LAUNCHER)
            setClassName(app.packageName, app.activityName)
        }
        startOnDisplay(context, intent, displayId, freeform)
        markRecent(app.packageName)
    }

    fun launch(context: Context, packageName: String, displayId: Int, freeform: Boolean) {
        val intent = context.packageManager.getLaunchIntentForPackage(packageName) ?: return
        startOnDisplay(context, intent, displayId, freeform)
        markRecent(packageName)
    }

    fun launchPackage(
        context: Context,
        packageName: String,
        activityName: String?,
        displayId: Int,
        freeform: Boolean
    ) {
        val intent = if (!activityName.isNullOrBlank()) {
            Intent(Intent.ACTION_MAIN).apply {
                addCategory(Intent.CATEGORY_LAUNCHER)
                setClassName(packageName, activityName)
            }
        } else {
            context.packageManager.getLaunchIntentForPackage(packageName) ?: return
        }
        startOnDisplay(context, intent, displayId, freeform)
        markRecent(packageName)
    }

    /**
     * Starts [intent] on [displayId]; when [freeform] is true the activity opens
     * in a floating window with cascading DeX-style bounds above the taskbar.
     */
    fun startOnDisplay(context: Context, intent: Intent, displayId: Int, freeform: Boolean) {
        val options = ActivityOptions.makeBasic()
        options.launchDisplayId = displayId

        // Always launch in FREEFORM on the DeX display:
        // - freeform=true  -> cascading landscape window (~76% x 82%)
        // - freeform=false -> maximized edge-to-edge landscape bounds (bypasses Android 16
        //                     portrait letterboxing on Facebook/Instagram/portrait-locked apps!)
        options.launchBounds = if (freeform) {
            calculateBounds(context, displayId)
        } else {
            calculateFullscreenBounds(context, displayId)
        }
        try {
            val method = ActivityOptions::class.java.getMethod(
                "setLaunchWindowingMode",
                Int::class.javaPrimitiveType
            )
            method.invoke(options, WINDOWING_MODE_FREEFORM)
        } catch (_: Throwable) {
            // Hidden API unavailable on this build.
        }

        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        lastLaunchAt = SystemClock.uptimeMillis()

        try {
            context.startActivity(intent, options.toBundle())
        } catch (_: Throwable) {
            try {
                context.startActivity(intent)
            } catch (_: Throwable) {
            }
        }
    }

    fun calculateFullscreenBounds(context: Context, displayId: Int): Rect {
        val metrics = displayMetrics(context, displayId)
        val windowBarPx = (WINDOW_BAR_DP * metrics.density + 0.5f).toInt()
        val taskbarPx = (TASKBAR_CLEARANCE_DP * metrics.density + 0.5f).toInt()
        return Rect(
            0,
            windowBarPx,
            max(1, metrics.widthPixels),
            max(windowBarPx + 100, metrics.heightPixels - taskbarPx)
        )
    }

    fun bringDesktopHome(context: Context, displayId: Int) {
        val intent = Intent(context, DesktopActivity::class.java).apply {
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_REORDER_TO_FRONT or Intent.FLAG_ACTIVITY_SINGLE_TOP)
        }
        val options = ActivityOptions.makeBasic()
        options.launchDisplayId = displayId
        val metrics = displayMetrics(context, displayId)
        options.launchBounds = Rect(
            0,
            0,
            max(1, metrics.widthPixels),
            max(1, metrics.heightPixels)
        )
        try {
            val method = ActivityOptions::class.java.getMethod(
                "setLaunchWindowingMode",
                Int::class.javaPrimitiveType
            )
            method.invoke(options, WINDOWING_MODE_FULLSCREEN)
        } catch (_: Throwable) {
            // Hidden API unavailable on this build.
        }
        try {
            context.startActivity(intent, options.toBundle())
        } catch (_: Throwable) {
            try {
                context.startActivity(intent)
            } catch (_: Throwable) {
            }
        }
    }

    /** Records [packageName] at the head of the MRU list (max 8 entries). */
    fun markRecent(packageName: String) {
        recentLaunched.remove(packageName)
        recentLaunched.add(0, packageName)
        while (recentLaunched.size > 8) recentLaunched.removeAt(recentLaunched.size - 1)
    }

    fun recentLaunched(): List<String> = recentLaunched.toList()

    fun isRecent(packageName: String): Boolean = recentLaunched.contains(packageName)

    fun removeRecent(packageName: String) {
        recentLaunched.remove(packageName)
    }

    fun clearRecent() {
        recentLaunched.clear()
    }

    fun syncRecent(openPackages: List<String>) {
        val openSet = openPackages.toSet()
        recentLaunched.retainAll(openSet)
        for (pkg in openPackages) {
            if (!recentLaunched.contains(pkg)) {
                recentLaunched.add(pkg)
            }
        }
        while (recentLaunched.size > 8) {
            recentLaunched.removeAt(recentLaunched.size - 1)
        }
    }

    // ----------------------------------------------------------- window bounds

    /**
     * Floating window bounds: ~80% x ~84% of the usable area between the 36dp
     * window control bar and 56dp taskbar, cascaded by +40px/+32px across 6
     * slots and clamped so windows stay on screen.
     */
    fun calculateBounds(context: Context, displayId: Int): Rect {
        val metrics = displayMetrics(context, displayId)
        val density = metrics.density

        val screenW = metrics.widthPixels
        val screenH = metrics.heightPixels
        val windowBarPx = (WINDOW_BAR_DP * density + 0.5f).toInt()
        val taskbarPx = (TASKBAR_CLEARANCE_DP * density + 0.5f).toInt()
        val usableH = max(1, screenH - taskbarPx - windowBarPx)

        var w = (screenW * 0.80f).toInt()
        var h = (usableH * 0.84f).toInt()
        w = w.coerceIn(1, screenW)
        h = h.coerceIn(1, usableH)

        val slot = cascadeIndex % CASCADE_SLOTS
        cascadeIndex = (cascadeIndex + 1) % CASCADE_SLOTS

        var left = ((screenW - w) / 2) + slot * CASCADE_DX
        var top = windowBarPx + ((usableH - h) / 2) + slot * CASCADE_DY

        left = left.coerceIn(0, max(0, screenW - w))
        top = top.coerceIn(windowBarPx, max(windowBarPx, screenH - taskbarPx - h))

        return Rect(left, top, left + w, top + h)
    }

    fun displayRealSize(context: Context, displayId: Int): Pair<Int, Int> {
        val metrics = displayMetrics(context, displayId)
        return metrics.widthPixels to metrics.heightPixels
    }

    private fun displayMetrics(context: Context, displayId: Int): DisplayMetrics {
        val out = DisplayMetrics()
        try {
            val dm = context.getSystemService(DisplayManager::class.java)
            val display: Display? = dm?.getDisplay(displayId)
            if (display != null) {
                display.getRealMetrics(out)
                return out
            }
        } catch (t: Throwable) {
            // Fall through to the context's own display metrics.
        }
        return context.resources.displayMetrics
    }
}
