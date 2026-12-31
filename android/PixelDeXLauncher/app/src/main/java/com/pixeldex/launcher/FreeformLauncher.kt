package com.pixeldex.launcher

import android.app.ActivityOptions
import android.content.Context
import android.content.Intent
import android.graphics.Rect
import android.hardware.display.DisplayManager
import android.util.DisplayMetrics
import android.view.Display
import kotlin.math.max
import kotlin.math.min

/**
 * Launches apps on a given display, optionally inside a Samsung DeX style
 * freeform (floating) window with cascading bounds, and keeps an MRU list of
 * recently launched packages so the taskbar can show running/recent apps even
 * without UsageStats access.
 */
object FreeformLauncher {

    /** WINDOWING_MODE_FREEFORM (hidden ActivityOptions API, invoked reflectively). */
    private const val WINDOWING_MODE_FREEFORM = 5

    private const val CASCADE_SLOTS = 6
    private const val CASCADE_DX = 40
    private const val CASCADE_DY = 32
    private const val TASKBAR_DP = 56

    /** MRU list of recently launched package names (newest first, max 8). */
    val recentLaunched: MutableList<String> = ArrayList()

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

        if (freeform) {
            options.launchBounds = calculateBounds(context, displayId)
            try {
                val method = ActivityOptions::class.java.getMethod(
                    "setLaunchWindowingMode",
                    Int::class.javaPrimitiveType
                )
                method.invoke(options, WINDOWING_MODE_FREEFORM)
            } catch (t: Throwable) {
                // Hidden API unavailable on this build: launchBounds alone still works.
            }
        }

        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        if (freeform) intent.addFlags(Intent.FLAG_ACTIVITY_LAUNCH_ADJACENT)

        try {
            context.startActivity(intent, options.toBundle())
        } catch (t: Throwable) {
            // Never let a single broken app crash the desktop.
            try {
                context.startActivity(intent)
            } catch (ignored: Throwable) {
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

    // ----------------------------------------------------------- window bounds

    /**
     * ~62% x ~72% of the usable display (minus the 56dp taskbar), cascaded by
     * +40px/+32px across 6 slots and clamped so windows stay on screen.
     */
    private fun calculateBounds(context: Context, displayId: Int): Rect {
        val metrics = displayMetrics(context, displayId)
        val density = metrics.density

        val screenW = metrics.widthPixels
        val taskbarPx = (TASKBAR_DP * density + 0.5f).toInt()
        val usableH = max(1, metrics.heightPixels - taskbarPx)

        val minW = (360 * density).toInt()
        val minH = (280 * density).toInt()

        var w = max(minW, (screenW * 0.62f).toInt())
        var h = max(minH, (usableH * 0.72f).toInt())
        w = min(w, screenW)
        h = min(h, usableH)

        val slot = cascadeIndex % CASCADE_SLOTS
        cascadeIndex = (cascadeIndex + 1) % CASCADE_SLOTS

        var left = ((screenW - w) / 2) + slot * CASCADE_DX
        var top = ((usableH - h) / 2) + slot * CASCADE_DY

        left = min(max(0, left), screenW - w)
        top = min(max(0, top), usableH - h)

        return Rect(left, top, left + w, top + h)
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
