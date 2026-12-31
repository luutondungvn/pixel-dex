package com.pixeldex.launcher

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.graphics.Color
import android.graphics.PixelFormat
import android.graphics.Rect
import android.graphics.Typeface
import android.hardware.display.DisplayManager
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.provider.Settings
import android.text.TextUtils
import android.util.Log
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.ViewGroup
import android.view.WindowManager
import android.widget.FrameLayout
import android.widget.HorizontalScrollView
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import kotlin.math.abs

/**
 * Mounts the single Pixel DeX bottom taskbar as ONE fixed, always-on-top bar
 * pinned to the bottom of the virtual display ([displayId] > 0), so there is
 * never a duplicate navigation bar and the taskbar stays visible over every
 * fullscreen or floating app.
 *
 * Also hosts a lightweight overlay Recent Apps strip above the taskbar and a
 * per-window Minimize / Fullscreen / Close control bar for every open app.
 */
object DexNavOverlay {

    @Volatile
    var onAppsChanged: (() -> Unit)? = null

    private val windowBars = LinkedHashMap<String, WindowBarEntry>()
    private val savedFloatingBounds = HashMap<String, Rect>()

    private data class WindowBarEntry(
        val view: LinearLayout,
        val lp: WindowManager.LayoutParams,
        var lastBounds: Rect,
        val btnMax: TextView,
        val titleView: TextView
    )

    private var wm: WindowManager? = null
    private var hostContainer: FrameLayout? = null
    private var attachedTaskbar: View? = null
    private var recentsOverlay: LinearLayout? = null
    private var activeDisplayId: Int = -1
    private var windowSyncReceiver: BroadcastReceiver? = null
    private var receiverContext: Context? = null

    fun isPinned(): Boolean = hostContainer != null

    /**
     * Detaches [taskbar] from its Activity parent and pins it fixed at the
     * bottom of [displayId] via an always-on-top system/accessibility overlay.
     * Returns true when pinned successfully.
     */
    fun attachPinnedTaskbar(context: Context, displayId: Int, taskbar: View): Boolean {
        if (displayId <= 0) return false
        if (hostContainer != null && activeDisplayId == displayId && attachedTaskbar === taskbar) {
            DexAccessibilityService.watchedDisplayId = displayId
            return true
        }
        detach()

        val appCtx = context.applicationContext
        val dm = appCtx.getSystemService(DisplayManager::class.java) ?: return false
        val display = dm.getDisplay(displayId) ?: return false

        val accService = DexAccessibilityService.serviceInstance()
        val useAccOverlay = accService != null
        if (!useAccOverlay && !Settings.canDrawOverlays(appCtx)) return false

        val baseCtx: Context = accService ?: appCtx
        val displayCtx = try {
            baseCtx.createDisplayContext(display)
        } catch (_: Throwable) {
            return false
        }
        val windowManager = displayCtx.getSystemService(WindowManager::class.java) ?: return false

        (taskbar.parent as? ViewGroup)?.removeView(taskbar)

        val host = FrameLayout(displayCtx)
        val density = displayCtx.resources.displayMetrics.density
        val barHeightPx = (56 * density + 0.5f).toInt()
        val childLp = FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT,
            barHeightPx,
            Gravity.BOTTOM or Gravity.START
        )
        host.addView(taskbar, childLp)

        val windowType = if (useAccOverlay) {
            WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY
        } else {
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
        }

        val lp = WindowManager.LayoutParams(
            WindowManager.LayoutParams.MATCH_PARENT,
            WindowManager.LayoutParams.WRAP_CONTENT,
            windowType,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or
                WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL or
                WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
            PixelFormat.TRANSLUCENT
        ).apply {
            gravity = Gravity.BOTTOM or Gravity.FILL_HORIZONTAL
            x = 0
            y = 0
            title = "PixelDeXPinnedTaskbar"
        }

        return try {
            windowManager.addView(host, lp)
            wm = windowManager
            hostContainer = host
            attachedTaskbar = taskbar
            activeDisplayId = displayId
            DexAccessibilityService.watchedDisplayId = displayId
            true
        } catch (_: Throwable) {
            host.removeAllViews()
            wm = null
            hostContainer = null
            attachedTaskbar = null
            activeDisplayId = -1
            false
        }
    }

    fun handleWindowsSync(appCtx: Context, raw: String) {
        val parsed = ArrayList<DexAccessibilityService.AppWindowInfo>()
        if (raw.isNotBlank()) {
            for (entry in raw.split(";")) {
                if (entry.isBlank()) continue
                val sep = entry.indexOf(':')
                if (sep <= 0) continue
                val pkg = entry.substring(0, sep)
                val nums = entry.substring(sep + 1).split(",")
                if (nums.size != 4) continue
                val l = nums[0].trim().toIntOrNull() ?: continue
                val t = nums[1].trim().toIntOrNull() ?: continue
                val r = nums[2].trim().toIntOrNull() ?: continue
                val b = nums[3].trim().toIntOrNull() ?: continue
                parsed.add(
                    DexAccessibilityService.AppWindowInfo(
                        parsed.size,
                        pkg,
                        Rect(l, t, r, b),
                        parsed.isEmpty()
                    )
                )
            }
        }
        var changed = false
        for (info in parsed) {
            if (!FreeformLauncher.isRecent(info.packageName)) {
                FreeformLauncher.markRecent(info.packageName)
                changed = true
            }
        }
        if (changed) onAppsChanged?.invoke()
        syncWindowBars(appCtx, activeDisplayId, parsed)
    }

    private fun registerWindowSyncReceiver(appCtx: Context) {
        val receiver = object : BroadcastReceiver() {
            override fun onReceive(context: Context?, intent: Intent?) {
                val raw = intent?.getStringExtra("windows").orEmpty()
                handleWindowsSync(appCtx, raw)
            }
        }
        try {
            appCtx.registerReceiver(
                receiver,
                IntentFilter(DexBridge.ACTION_WINDOWS_SYNC),
                Context.RECEIVER_EXPORTED
            )
            windowSyncReceiver = receiver
            receiverContext = appCtx
        } catch (_: Throwable) {
            windowSyncReceiver = null
            receiverContext = null
        }
    }

    // ------------------------------------------------------- per-window bars

    fun syncWindowBars(
        context: Context,
        displayId: Int,
        windows: List<DexAccessibilityService.AppWindowInfo>
    ) {
        if (Looper.myLooper() != Looper.getMainLooper()) {
            Handler(Looper.getMainLooper()).post {
                syncWindowBars(context, displayId, windows)
            }
            return
        }

        val manager = wm
        val host = hostContainer
        if (manager == null || host == null || activeDisplayId != displayId) {
            Log.i("PixelDeXOverlay", "sync skipped: mgr=${manager != null} host=${host != null} active=$activeDisplayId req=$displayId n=${windows.size}")
            if (windows.isEmpty()) hideAllWindowBars()
            return
        }

        if (windows.isEmpty()) {
            hideAllWindowBars()
            return
        }

        val wanted = windows.map { it.packageName }.toSet()
        val stale = windowBars.keys.filter { it !in wanted }
        for (pkg in stale) {
            removeWindowBar(pkg, clearSaved = true)
        }

        val appCtx = context.applicationContext
        val displayCtx = host.context
        val density = displayCtx.resources.displayMetrics.density
        fun dp(v: Int): Int = (v * density + 0.5f).toInt()
        val prefs = PrefsStore(appCtx)
        val palette = DexThemeStyler.palette(displayCtx, prefs.uiTheme, prefs.uiDarkMode)
        val barH = dp(FreeformLauncher.WINDOW_BAR_DP)
        val taskbarH = dp(
            if (palette.isGlass) FreeformLauncher.TASKBAR_CLEARANCE_DP
            else FreeformLauncher.TASKBAR_DP
        )
        val (screenW, screenH) = FreeformLauncher.displayRealSize(appCtx, displayId)
        val usableH = (screenH - taskbarH - barH).coerceAtLeast(200)
        val useAccOverlay = DexAccessibilityService.serviceInstance() != null

        fun toggleMaximize(pkg: String) {
            val entry = windowBars[pkg] ?: return
            val b = entry.lastBounds
            val isMaxNow = b.width() >= screenW - dp(24) && b.height() >= usableH - dp(48)
            val target: Rect
            if (isMaxNow) {
                target = savedFloatingBounds[pkg]
                    ?: FreeformLauncher.calculateBounds(appCtx, displayId)
                entry.btnMax.text = "□"
            } else {
                savedFloatingBounds[pkg] = Rect(b)
                target = FreeformLauncher.calculateFullscreenBounds(appCtx, displayId)
                entry.btnMax.text = "❐"
            }
            DexBridge.resizeTask(displayId, pkg, target)
        }

        for (info in windows) {
            val isMax = info.bounds.width() >= screenW - dp(24) &&
                info.bounds.height() >= usableH - dp(48)
            val barX = info.bounds.left.coerceIn(0, (screenW - dp(220)).coerceAtLeast(0))
            val maxBarW = (screenW - barX).coerceAtLeast(1)
            val minBarW = dp(220).coerceAtMost(maxBarW)
            val barW = info.bounds.width().coerceIn(minBarW, maxBarW)
            val barY = (info.bounds.top - barH).coerceAtLeast(0)

            val existing = windowBars[info.packageName]
            if (existing != null) {
                existing.lastBounds = Rect(info.bounds)
                existing.btnMax.text = if (isMax) "❐" else "□"
                val lp = existing.lp
                if (lp.x != barX || lp.y != barY || lp.width != barW || lp.height != barH) {
                    lp.x = barX
                    lp.y = barY
                    lp.width = barW
                    lp.height = barH
                    try {
                        manager.updateViewLayout(existing.view, lp)
                    } catch (t: Throwable) {
                        Log.w("PixelDeXOverlay", "updateViewLayout failed for ${info.packageName}: $t")
                    }
                }
                continue
            }

            val lp = WindowManager.LayoutParams(
                barW,
                barH,
                if (useAccOverlay) {
                    WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY
                } else {
                    WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
                },
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or
                    WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL or
                    WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN or
                    WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS,
                PixelFormat.TRANSLUCENT
            ).apply {
                gravity = Gravity.TOP or Gravity.START
                x = barX
                y = barY
                title = "PixelDeXWinBar_${info.packageName}"
            }

            val bar = LinearLayout(displayCtx).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                setPadding(dp(10), 0, dp(10), 0)
                background = DexThemeStyler.chromeSurface(
                    palette,
                    radiusPx = if (isMax) 0f else dp(12).toFloat(),
                    isTaskbar = false,
                    strokePx = dp(1).coerceAtLeast(1)
                )
                elevation = dp(6).toFloat()
            }

            val app = try {
                AppRepository.byPackage(appCtx, info.packageName)
            } catch (_: Throwable) {
                null
            }

            val titleArea = LinearLayout(displayCtx).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                layoutParams = LinearLayout.LayoutParams(
                    0,
                    LinearLayout.LayoutParams.MATCH_PARENT,
                    1f
                )
            }
            val icon = ImageView(displayCtx).apply {
                layoutParams = LinearLayout.LayoutParams(dp(18), dp(18)).apply {
                    marginEnd = dp(6)
                }
                if (app != null) {
                    setImageDrawable(app.icon)
                } else {
                    setImageResource(android.R.drawable.sym_def_app_icon)
                }
            }
            val label = TextView(displayCtx).apply {
                text = app?.label ?: info.packageName
                textSize = 12f
                setTypeface(typeface, Typeface.BOLD)
                maxLines = 1
                ellipsize = TextUtils.TruncateAt.END
                setTextColor(palette.textPrimary)
                layoutParams = LinearLayout.LayoutParams(
                    0,
                    LinearLayout.LayoutParams.WRAP_CONTENT,
                    1f
                )
            }
            titleArea.addView(icon)
            titleArea.addView(label)

            var downRawX = 0f
            var downRawY = 0f
            var startX = 0
            var startY = 0
            var startWinLeft = info.bounds.left
            var startWinTop = info.bounds.top
            var winW = info.bounds.width().coerceAtLeast(1)
            var winH = info.bounds.height().coerceAtLeast(1)
            var dragging = false
            var lastTapMs = 0L

            titleArea.setOnTouchListener { _, event ->
                when (event.actionMasked) {
                    MotionEvent.ACTION_DOWN -> {
                        downRawX = event.rawX
                        downRawY = event.rawY
                        startX = lp.x
                        startY = lp.y
                        val b = windowBars[info.packageName]?.lastBounds ?: info.bounds
                        startWinLeft = b.left
                        startWinTop = b.top
                        winW = b.width().coerceAtLeast(1)
                        winH = b.height().coerceAtLeast(1)
                        dragging = false
                        true
                    }
                    MotionEvent.ACTION_MOVE -> {
                        val dx = event.rawX - downRawX
                        val dy = event.rawY - downRawY
                        if (!dragging && (abs(dx) > dp(8) || abs(dy) > dp(8))) {
                            dragging = true
                        }
                        if (dragging) {
                            val maxBarX = (screenW - lp.width).coerceAtLeast(0)
                            val maxBarY = (screenH - taskbarH - barH).coerceAtLeast(0)
                            lp.x = (startX + dx.toInt()).coerceIn(0, maxBarX)
                            lp.y = (startY + dy.toInt()).coerceIn(0, maxBarY)
                            try {
                                manager.updateViewLayout(bar, lp)
                            } catch (t: Throwable) {
                                Log.w("PixelDeXOverlay", "updateViewLayout failed for ${info.packageName}: $t")
                            }
                        }
                        true
                    }
                    MotionEvent.ACTION_UP -> {
                        if (dragging) {
                            dragging = false
                            val maxLeft = (screenW - winW).coerceAtLeast(0)
                            val newLeft = (startWinLeft + (lp.x - startX))
                                .coerceIn(0, maxLeft)
                            val maxTop = (screenH - taskbarH - winH).coerceAtLeast(barH)
                            val newTop = (startWinTop + (lp.y - startY))
                                .coerceIn(barH, maxTop)
                            val newRect = Rect(newLeft, newTop, newLeft + winW, newTop + winH)
                            DexBridge.resizeTask(displayId, info.packageName, newRect)
                        } else {
                            val now = SystemClock.uptimeMillis()
                            if (now - lastTapMs <= 320L) {
                                lastTapMs = 0L
                                toggleMaximize(info.packageName)
                            } else {
                                lastTapMs = now
                            }
                        }
                        true
                    }
                    MotionEvent.ACTION_CANCEL -> {
                        dragging = false
                        true
                    }
                    else -> false
                }
            }

            fun makePill(text: String, desc: String): TextView = TextView(displayCtx).apply {
                this.text = text
                contentDescription = desc
                textSize = 13f
                setTypeface(typeface, Typeface.BOLD)
                gravity = Gravity.CENTER
                setTextColor(palette.textPrimary)
                background = DexThemeStyler.pillDrawable(palette.pillIdleBg, dp(8).toFloat())
                layoutParams = LinearLayout.LayoutParams(dp(34), dp(26)).apply {
                    marginStart = dp(4)
                }
                isClickable = true
                isFocusable = true
            }

            val btnMin = makePill("—", "Minimize")
            btnMin.setOnClickListener {
                hideAllWindowBars()
                FreeformLauncher.bringDesktopHome(appCtx, displayId)
            }

            val btnMax = makePill(if (isMax) "❐" else "□", "Fullscreen")
            btnMax.setOnClickListener {
                toggleMaximize(info.packageName)
            }

            val btnClose = makePill("✕", "Close")
            btnClose.background = DexThemeStyler.pillDrawable(0x38EF4444.toInt(), dp(8).toFloat())
            btnClose.setTextColor(
                if (palette.isDark) 0xFFFF6B6B.toInt() else 0xFFDC2626.toInt()
            )
            btnClose.setOnClickListener {
                removeWindowBar(info.packageName, clearSaved = false)
                savedFloatingBounds.remove(info.packageName)
                FreeformLauncher.removeRecent(info.packageName)
                DexBridge.closeApp(displayId, info.packageName)
                onAppsChanged?.invoke()
            }

            bar.addView(titleArea)
            bar.addView(btnMin)
            bar.addView(btnMax)
            bar.addView(btnClose)

            val entry = WindowBarEntry(bar, lp, Rect(info.bounds), btnMax, label)
            try {
                manager.addView(bar, lp)
                windowBars[info.packageName] = entry
                Log.i("PixelDeXOverlay", "added winbar ${info.packageName} at ($barX,$barY ${barW}x${barH})")
            } catch (t: Throwable) {
                Log.w("PixelDeXOverlay", "addView failed for ${info.packageName}: $t")
            }
        }
    }

    fun hideAllWindowBars() {
        if (Looper.myLooper() != Looper.getMainLooper()) {
            Handler(Looper.getMainLooper()).post { hideAllWindowBars() }
            return
        }
        val manager = wm
        val entries = windowBars.values.toList()
        windowBars.clear()
        if (manager != null) {
            for (entry in entries) {
                try {
                    manager.removeViewImmediate(entry.view)
                } catch (_: Throwable) {
                }
            }
        }
    }

    fun refreshTheme(context: Context) {
        if (Looper.myLooper() != Looper.getMainLooper()) {
            Handler(Looper.getMainLooper()).post { refreshTheme(context) }
            return
        }
        hideAllWindowBars()
        DexAccessibilityService.requestWindowSync()
        DexBridge.requestWindowSync()
    }

    private fun removeWindowBar(packageName: String, clearSaved: Boolean) {
        val entry = windowBars.remove(packageName) ?: return
        if (clearSaved) savedFloatingBounds.remove(packageName)
        val manager = wm
        if (manager != null) {
            try {
                manager.removeViewImmediate(entry.view)
            } catch (_: Throwable) {
            }
        }
    }

    // ------------------------------------------------------- recents popup

    /** Shows or hides a floating Recent Apps switcher directly above the pinned taskbar. */
    fun toggleRecentsPopup(context: Context, displayId: Int) {
        if (recentsOverlay != null) {
            hideRecentsPopup()
            return
        }
        val manager = wm ?: return
        val host = hostContainer ?: return
        val displayCtx = host.context
        val appCtx = context.applicationContext
        val prefs = PrefsStore(appCtx)
        val palette = DexThemeStyler.palette(displayCtx, prefs.uiTheme, prefs.uiDarkMode)
        val density = displayCtx.resources.displayMetrics.density
        fun dp(v: Int): Int = (v * density + 0.5f).toInt()

        val allApps = AppRepository.loadApps(appCtx, force = false)
        val apps = FreeformLauncher.recentLaunched()
            .mapNotNull { pkg -> allApps.firstOrNull { it.packageName == pkg } }

        val panel = LinearLayout(displayCtx).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(10), dp(8), dp(10), dp(8))
            background = DexThemeStyler.chromeSurface(
                palette,
                radiusPx = dp(if (palette.isGlass) 22 else 20).toFloat(),
                isTaskbar = false,
                strokePx = dp(1).coerceAtLeast(1)
            )
            elevation = dp(12).toFloat()
        }

        val header = LinearLayout(displayCtx).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(0, 0, 0, dp(8))
        }
        val title = TextView(displayCtx).apply {
            text = "Open Apps (${apps.size})"
            textSize = 13f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(palette.textPrimary)
            layoutParams = LinearLayout.LayoutParams(
                0,
                LinearLayout.LayoutParams.WRAP_CONTENT,
                1f
            )
        }
        header.addView(title)
        if (apps.isNotEmpty()) {
            val closeAll = TextView(displayCtx).apply {
                text = "Close All"
                textSize = 11f
                setTypeface(typeface, Typeface.BOLD)
                setTextColor(Color.WHITE)
                gravity = Gravity.CENTER
                setPadding(dp(12), dp(5), dp(12), dp(5))
                background = DexThemeStyler.pillDrawable(0xFFDC2626.toInt(), dp(12).toFloat())
                isClickable = true
                setOnClickListener {
                    hideRecentsPopup()
                    hideAllWindowBars()
                    savedFloatingBounds.clear()
                    FreeformLauncher.clearRecent()
                    DexBridge.closeAll(displayId)
                    onAppsChanged?.invoke()
                    FreeformLauncher.bringDesktopHome(appCtx, displayId)
                }
            }
            header.addView(closeAll)
        }
        panel.addView(header)

        val scroll = HorizontalScrollView(displayCtx).apply {
            isHorizontalScrollBarEnabled = false
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            )
        }
        val cards = LinearLayout(displayCtx).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        if (apps.isEmpty()) {
            val empty = TextView(displayCtx).apply {
                text = "No recent apps yet"
                textSize = 12f
                setTextColor(palette.textSecondary)
                setPadding(dp(12), dp(6), dp(12), dp(6))
                setOnClickListener { hideRecentsPopup() }
            }
            cards.addView(empty)
        } else {
            for (app in apps.take(8)) {
                val card = FrameLayout(displayCtx).apply {
                    layoutParams = LinearLayout.LayoutParams(
                        dp(84),
                        LinearLayout.LayoutParams.WRAP_CONTENT
                    ).apply {
                        marginStart = dp(2)
                        marginEnd = dp(2)
                    }
                }
                val item = LinearLayout(displayCtx).apply {
                    orientation = LinearLayout.VERTICAL
                    gravity = Gravity.CENTER_HORIZONTAL
                    setPadding(dp(8), dp(6), dp(8), dp(6))
                    background = DexThemeStyler.pillDrawable(palette.pillIdleBg, dp(12).toFloat())
                    layoutParams = FrameLayout.LayoutParams(
                        FrameLayout.LayoutParams.MATCH_PARENT,
                        FrameLayout.LayoutParams.WRAP_CONTENT
                    )
                    setOnClickListener {
                        hideRecentsPopup()
                        FreeformLauncher.launch(appCtx, app, displayId, prefs.defaultFreeform)
                    }
                }
                val iv = ImageView(displayCtx).apply {
                    setImageDrawable(app.icon)
                    layoutParams = LinearLayout.LayoutParams(dp(34), dp(34))
                }
                val tv = TextView(displayCtx).apply {
                    text = app.label
                    textSize = 10f
                    maxLines = 1
                    ellipsize = TextUtils.TruncateAt.END
                    gravity = Gravity.CENTER
                    setTextColor(palette.textPrimary)
                    layoutParams = LinearLayout.LayoutParams(
                        LinearLayout.LayoutParams.MATCH_PARENT,
                        LinearLayout.LayoutParams.WRAP_CONTENT
                    )
                }
                item.addView(iv)
                item.addView(tv)

                val closeBtn = TextView(displayCtx).apply {
                    text = "✕"
                    textSize = 10f
                    setTypeface(typeface, Typeface.BOLD)
                    setTextColor(Color.WHITE)
                    gravity = Gravity.CENTER
                    background = DexThemeStyler.pillDrawable(0xCCDC2626.toInt(), dp(11).toFloat())
                    layoutParams = FrameLayout.LayoutParams(dp(22), dp(22)).apply {
                        gravity = Gravity.TOP or Gravity.END
                    }
                    setOnClickListener {
                        FreeformLauncher.removeRecent(app.packageName)
                        DexBridge.closeApp(displayId, app.packageName)
                        onAppsChanged?.invoke()
                        hideRecentsPopup()
                        toggleRecentsPopup(context, displayId)
                    }
                }
                card.addView(item)
                card.addView(closeBtn)
                cards.addView(card)
            }
        }
        scroll.addView(
            cards,
            FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.WRAP_CONTENT,
                FrameLayout.LayoutParams.WRAP_CONTENT
            )
        )
        panel.addView(scroll)

        val accService = DexAccessibilityService.serviceInstance()
        val windowType = if (accService != null) {
            WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY
        } else {
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
        }

        val lp = WindowManager.LayoutParams(
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.WRAP_CONTENT,
            windowType,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or
                WindowManager.LayoutParams.FLAG_WATCH_OUTSIDE_TOUCH or
                WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
            PixelFormat.TRANSLUCENT
        ).apply {
            gravity = Gravity.BOTTOM or Gravity.CENTER_HORIZONTAL
            y = dp(68)
            this.title = "PixelDeXRecentsPopup"
        }

        panel.setOnTouchListener { _, event ->
            if (event.action == MotionEvent.ACTION_OUTSIDE) {
                hideRecentsPopup()
                true
            } else false
        }

        try {
            manager.addView(panel, lp)
            recentsOverlay = panel
        } catch (_: Throwable) {
            recentsOverlay = null
        }
    }

    fun hideRecentsPopup() {
        val view = recentsOverlay
        val manager = wm
        recentsOverlay = null
        if (view != null && manager != null) {
            try {
                manager.removeViewImmediate(view)
            } catch (_: Throwable) {
            }
        }
    }

    fun detach() {
        hideRecentsPopup()
        hideAllWindowBars()
        val rx = windowSyncReceiver
        val rxCtx = receiverContext
        if (rx != null && rxCtx != null) {
            try {
                rxCtx.unregisterReceiver(rx)
            } catch (_: Throwable) {
            }
        }
        windowSyncReceiver = null
        receiverContext = null
        savedFloatingBounds.clear()
        val host = hostContainer
        val manager = wm
        hostContainer = null
        attachedTaskbar = null
        wm = null
        activeDisplayId = -1
        DexAccessibilityService.watchedDisplayId = -1
        if (host != null && manager != null) {
            try {
                manager.removeViewImmediate(host)
            } catch (_: Throwable) {
            }
            host.removeAllViews()
        }
    }
}
