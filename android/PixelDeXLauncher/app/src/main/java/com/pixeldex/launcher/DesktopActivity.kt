package com.pixeldex.launcher

import android.app.DownloadManager
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.graphics.Rect
import android.media.AudioManager
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.net.Uri
import android.os.BatteryManager
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.text.Editable
import android.text.TextWatcher
import android.view.Gravity
import android.view.LayoutInflater
import android.view.MotionEvent
import android.view.View
import android.view.ViewGroup
import android.view.inputmethod.InputMethodManager
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.ImageButton
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.PopupMenu
import android.widget.SeekBar
import android.widget.Switch
import android.widget.TextView
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import androidx.recyclerview.widget.GridLayoutManager
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.concurrent.Executors

class DesktopActivity : AppCompatActivity(), DexNotificationListener.Listener {

    private lateinit var prefs: PrefsStore
    private lateinit var desktopArea: FrameLayout
    private lateinit var desktopIcons: RecyclerView
    private lateinit var panelScrim: View
    private lateinit var appDrawer: LinearLayout
    private lateinit var quickPanel: LinearLayout
    private lateinit var notificationPanel: LinearLayout
    private lateinit var drawerGrid: RecyclerView
    private lateinit var searchApps: EditText
    private lateinit var appCount: TextView
    private lateinit var taskbarPinned: LinearLayout
    private lateinit var taskbarRecent: LinearLayout
    private lateinit var taskbarDividerRecent: View
    private lateinit var taskbarMainArea: FrameLayout
    private lateinit var slotLeft: LinearLayout
    private lateinit var slotCenter: LinearLayout
    private lateinit var slotRight: LinearLayout
    private lateinit var navGroup: LinearLayout
    private lateinit var appDeckGroup: LinearLayout
    private lateinit var btnNavLeft: TextView
    private lateinit var btnNavCenter: TextView
    private lateinit var btnNavRight: TextView
    private lateinit var btnDeckLeft: TextView
    private lateinit var btnDeckCenter: TextView
    private lateinit var btnDeckRight: TextView
    private lateinit var notifBadge: TextView
    private lateinit var notifEmpty: TextView
    private lateinit var notificationList: RecyclerView
    private lateinit var clockText: TextView
    private lateinit var dateText: TextView
    private lateinit var batteryText: TextView
    private lateinit var wifiIcon: ImageView
    private lateinit var switchFreeform: Switch
    private lateinit var launchModeValue: TextView
    private lateinit var volumeSeek: SeekBar

    private val handler = Handler(Looper.getMainLooper())
    private val ioExecutor = Executors.newSingleThreadExecutor()

    private var allApps: List<AppEntry> = emptyList()
    private lateinit var desktopAdapter: DesktopIconAdapter
    private lateinit var drawerAdapter: DrawerIconAdapter
    private lateinit var notifAdapter: NotificationAdapter

    private val timeFormat = SimpleDateFormat("HH:mm", Locale.getDefault())
    private val dateFormat = SimpleDateFormat("MMM d", Locale.getDefault())

    private val pickFilesLauncher = registerForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris ->
        if (uris.isNullOrEmpty()) return@registerForActivityResult
        exportUrisToPc(uris)
    }

    private val clockTicker = object : Runnable {
        override fun run() {
            updateClock()
            handler.postDelayed(this, 15000L)
        }
    }

    private val batteryReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context?, intent: Intent?) {
            if (intent?.action != Intent.ACTION_BATTERY_CHANGED) return
            val level = intent.getIntExtra(BatteryManager.EXTRA_LEVEL, -1)
            val scale = intent.getIntExtra(BatteryManager.EXTRA_SCALE, 100)
            val pct = if (level >= 0) (level * 100 / scale.coerceAtLeast(1)) else -1
            batteryText.text = if (pct >= 0) "$pct%" else "--%"
        }
    }

    private val timeReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context?, intent: Intent?) {
            updateClock()
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_desktop)
        prefs = PrefsStore(this)
        prefs.ensureDefaults(this)
        bindViews()
        setupDesktop()
        setupDrawer()
        setupQuickPanel()
        setupNotifications()
        setupTaskbar()
        refreshAll()
        DexNotificationListener.register(this)
    }

    override fun onResume() {
        super.onResume()
        hideSystemBars()
        refreshAll()
        updateWifi()
        handler.removeCallbacks(clockTicker)
        handler.post(clockTicker)
        try {
            registerReceiver(batteryReceiver, IntentFilter(Intent.ACTION_BATTERY_CHANGED))
        } catch (_: Throwable) {}
        val timeFilter = IntentFilter().apply {
            addAction(Intent.ACTION_TIME_TICK)
            addAction(Intent.ACTION_TIME_CHANGED)
            addAction(Intent.ACTION_TIMEZONE_CHANGED)
        }
        try {
            registerReceiver(timeReceiver, timeFilter)
        } catch (_: Throwable) {}
    }

    override fun onPause() {
        super.onPause()
        handler.removeCallbacks(clockTicker)
        try { unregisterReceiver(batteryReceiver) } catch (_: Throwable) {}
        try { unregisterReceiver(timeReceiver) } catch (_: Throwable) {}
    }

    override fun onDestroy() {
        super.onDestroy()
        DexNotificationListener.unregister(this)
        ioExecutor.shutdown()
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus) hideSystemBars()
    }

    override fun onBackPressed() {
        if (closePanels()) return
        // Keep desktop alive; don't finish.
    }

    override fun onNotificationsChanged(items: List<DexNotif>) {
        runOnUiThread {
            notifAdapter.submit(items)
            notifBadge.visibility = if (items.isNotEmpty()) View.VISIBLE else View.GONE
            notifBadge.text = if (items.size > 99) "99+" else items.size.toString()
            notifEmpty.visibility = if (items.isEmpty()) View.VISIBLE else View.GONE
        }
    }

    private fun bindViews() {
        desktopArea = findViewById(R.id.desktopArea)
        desktopIcons = findViewById(R.id.desktopIcons)
        panelScrim = findViewById(R.id.panelScrim)
        appDrawer = findViewById(R.id.appDrawer)
        quickPanel = findViewById(R.id.quickPanel)
        notificationPanel = findViewById(R.id.notificationPanel)
        drawerGrid = findViewById(R.id.drawerGrid)
        searchApps = findViewById(R.id.searchApps)
        appCount = findViewById(R.id.appCount)
        taskbarPinned = findViewById(R.id.taskbarPinned)
        taskbarRecent = findViewById(R.id.taskbarRecent)
        taskbarDividerRecent = findViewById(R.id.taskbarDividerRecent)
        taskbarMainArea = findViewById(R.id.taskbarMainArea)
        slotLeft = findViewById(R.id.slotLeft)
        slotCenter = findViewById(R.id.slotCenter)
        slotRight = findViewById(R.id.slotRight)
        navGroup = findViewById(R.id.navGroup)
        appDeckGroup = findViewById(R.id.appDeckGroup)
        btnNavLeft = findViewById(R.id.btnNavLeft)
        btnNavCenter = findViewById(R.id.btnNavCenter)
        btnNavRight = findViewById(R.id.btnNavRight)
        btnDeckLeft = findViewById(R.id.btnDeckLeft)
        btnDeckCenter = findViewById(R.id.btnDeckCenter)
        btnDeckRight = findViewById(R.id.btnDeckRight)
        notifBadge = findViewById(R.id.notifBadge)
        notifEmpty = findViewById(R.id.notifEmpty)
        notificationList = findViewById(R.id.notificationList)
        clockText = findViewById(R.id.clockText)
        dateText = findViewById(R.id.dateText)
        batteryText = findViewById(R.id.batteryText)
        wifiIcon = findViewById(R.id.wifiIcon)
        switchFreeform = findViewById(R.id.switchFreeform)
        launchModeValue = findViewById(R.id.launchModeValue)
        volumeSeek = findViewById(R.id.volumeSeek)

        panelScrim.setOnClickListener { closePanels() }
        desktopArea.setOnClickListener { closePanels() }
        findViewById<View>(R.id.root).setOnClickListener { /* consume background */ }
    }

    private fun setupDesktop() {
        desktopAdapter = DesktopIconAdapter(
            onClick = { app -> launchApp(app, prefs.defaultFreeform) },
            onMenu = { anchor, app -> showAppMenu(anchor, app, fromDesktop = true) }
        )
        desktopIcons.layoutManager = GridLayoutManager(this, 1, RecyclerView.HORIZONTAL, false)
        desktopIcons.adapter = desktopAdapter
        desktopIcons.addItemDecoration(GridSpacingDecoration())
        // Make desktop grid fill in columns vertically by using a custom span based on height post-layout
        desktopIcons.post { layoutDesktopGrid() }
    }

    private fun layoutDesktopGrid() {
        val h = desktopIcons.height.takeIf { it > 0 } ?: return
        val rowHeightPx = dp(104)
        val rows = (h / rowHeightPx).coerceAtLeast(3)
        val lm = desktopIcons.layoutManager as? GridLayoutManager
        if (lm == null || lm.spanCount != rows) {
            desktopIcons.layoutManager = GridLayoutManager(this, rows, RecyclerView.HORIZONTAL, false)
        }
    }

    private fun setupDrawer() {
        drawerAdapter = DrawerIconAdapter(
            onClick = { app ->
                launchApp(app, prefs.defaultFreeform)
                closePanels()
            },
            onMenu = { anchor, app -> showAppMenu(anchor, app, fromDesktop = false) }
        )
        drawerGrid.layoutManager = GridLayoutManager(this, 5)
        drawerGrid.adapter = drawerAdapter

        searchApps.addTextChangedListener(object : TextWatcher {
            override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) {}
            override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) {}
            override fun afterTextChanged(s: Editable?) {
                filterDrawer(s?.toString().orEmpty())
            }
        })
    }

    private fun setupQuickPanel() {
        switchFreeform.isChecked = prefs.defaultFreeform
        updateLaunchModeLabel()
        switchFreeform.setOnCheckedChangeListener { _, isChecked ->
            prefs.defaultFreeform = isChecked
            updateLaunchModeLabel()
        }

        val audio = getSystemService(Context.AUDIO_SERVICE) as AudioManager
        val max = audio.getStreamMaxVolume(AudioManager.STREAM_MUSIC)
        val cur = audio.getStreamVolume(AudioManager.STREAM_MUSIC)
        volumeSeek.max = max
        volumeSeek.progress = cur
        volumeSeek.setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
            override fun onProgressChanged(seekBar: SeekBar?, progress: Int, fromUser: Boolean) {
                if (fromUser) {
                    audio.setStreamVolume(AudioManager.STREAM_MUSIC, progress, 0)
                }
            }
            override fun onStartTrackingTouch(seekBar: SeekBar?) {}
            override fun onStopTrackingTouch(seekBar: SeekBar?) {}
        })

        findViewById<TextView>(R.id.btnOpenSettings).setOnClickListener {
            closePanels()
            launchIntent(Intent(Settings.ACTION_SETTINGS), freeform = true)
        }
        findViewById<TextView>(R.id.btnOpenDownloads).setOnClickListener {
            closePanels()
            openDownloads()
        }

        btnNavLeft.setOnClickListener { setNavPosition(PrefsStore.POS_LEFT) }
        btnNavCenter.setOnClickListener { setNavPosition(PrefsStore.POS_CENTER) }
        btnNavRight.setOnClickListener { setNavPosition(PrefsStore.POS_RIGHT) }

        btnDeckLeft.setOnClickListener { setDeckPosition(PrefsStore.POS_LEFT) }
        btnDeckCenter.setOnClickListener { setDeckPosition(PrefsStore.POS_CENTER) }
        btnDeckRight.setOnClickListener { setDeckPosition(PrefsStore.POS_RIGHT) }
    }

    private fun setupNotifications() {
        notifAdapter = NotificationAdapter { notif ->
            closePanels()
            launchPackageName(notif.packageName, prefs.defaultFreeform)
        }
        notificationList.layoutManager = LinearLayoutManager(this)
        notificationList.adapter = notifAdapter
        findViewById<TextView>(R.id.btnClearNotifs).setOnClickListener {
            DexNotificationListener.clearAll()
        }
    }

    private fun setupTaskbar() {
        findViewById<ImageButton>(R.id.btnApps).setOnClickListener { togglePanel(appDrawer) }
        findViewById<ImageButton>(R.id.btnQuickSettings).setOnClickListener { togglePanel(quickPanel) }
        findViewById<ImageButton>(R.id.btnNotifications).setOnClickListener { togglePanel(notificationPanel) }
        findViewById<ImageButton>(R.id.btnSendToPc).setOnClickListener {
            closePanels()
            pickFilesLauncher.launch(arrayOf("*/*"))
        }

        findViewById<ImageButton>(R.id.btnNavBack).setOnClickListener {
            if (!closePanels()) {
                if (!DexAccessibilityService.goBack()) {
                    onBackPressedDispatcher.onBackPressed()
                }
            }
        }
        findViewById<ImageButton>(R.id.btnNavHome).setOnClickListener {
            closePanels()
            if (!DexAccessibilityService.goHome()) {
                val homeIntent = Intent(this, DesktopActivity::class.java)
                    .addFlags(Intent.FLAG_ACTIVITY_REORDER_TO_FRONT)
                startActivity(homeIntent)
            }
        }
        findViewById<ImageButton>(R.id.btnNavRecents).setOnClickListener {
            closePanels()
            if (!DexAccessibilityService.openRecents()) {
                Toast.makeText(this, "Enable Pixel DeX Navigation accessibility service for Recents", Toast.LENGTH_SHORT).show()
            }
        }

        // Right-click or long-press on taskbar to move Nav Buttons or App Deck directly
        taskbarMainArea.setOnLongClickListener {
            showTaskbarPositionMenu(it)
            true
        }
        taskbarMainArea.setOnGenericMotionListener { view, event ->
            if (event.action == MotionEvent.ACTION_BUTTON_PRESS && event.isButtonPressed(MotionEvent.BUTTON_SECONDARY)) {
                showTaskbarPositionMenu(view)
                true
            } else false
        }

        applyTaskbarLayout()
    }

    private fun setNavPosition(pos: String) {
        prefs.navPosition = pos
        applyTaskbarLayout()
    }

    private fun setDeckPosition(pos: String) {
        prefs.deckPosition = pos
        applyTaskbarLayout()
    }

    private fun showTaskbarPositionMenu(anchor: View) {
        val menu = PopupMenu(this, anchor)
        menu.menu.add("Nav Buttons -> Left")
        menu.menu.add("Nav Buttons -> Center")
        menu.menu.add("Nav Buttons -> Right")
        menu.menu.add("App Deck -> Left")
        menu.menu.add("App Deck -> Center")
        menu.menu.add("App Deck -> Right")
        menu.setOnMenuItemClickListener { item ->
            when (item.title.toString()) {
                "Nav Buttons -> Left" -> setNavPosition(PrefsStore.POS_LEFT)
                "Nav Buttons -> Center" -> setNavPosition(PrefsStore.POS_CENTER)
                "Nav Buttons -> Right" -> setNavPosition(PrefsStore.POS_RIGHT)
                "App Deck -> Left" -> setDeckPosition(PrefsStore.POS_LEFT)
                "App Deck -> Center" -> setDeckPosition(PrefsStore.POS_CENTER)
                "App Deck -> Right" -> setDeckPosition(PrefsStore.POS_RIGHT)
            }
            true
        }
        menu.show()
    }

    private fun applyTaskbarLayout() {
        val navPos = prefs.navPosition
        val deckPos = prefs.deckPosition

        // Clear all three slots cleanly before re-attaching groups
        (navGroup.parent as? ViewGroup)?.removeView(navGroup)
        (appDeckGroup.parent as? ViewGroup)?.removeView(appDeckGroup)
        slotLeft.removeAllViews()
        slotCenter.removeAllViews()
        slotRight.removeAllViews()

        fun slotFor(pos: String): LinearLayout = when (pos) {
            PrefsStore.POS_CENTER -> slotCenter
            PrefsStore.POS_RIGHT -> slotRight
            else -> slotLeft
        }

        if (navPos == deckPos) {
            val slot = slotFor(navPos)
            val divider = View(this).apply {
                layoutParams = LinearLayout.LayoutParams(dp(1), dp(24)).apply {
                    marginStart = dp(8)
                    marginEnd = dp(8)
                }
                setBackgroundColor(getColor(R.color.taskbar_line))
            }
            if (navPos == PrefsStore.POS_RIGHT) {
                slot.addView(appDeckGroup)
                slot.addView(divider)
                slot.addView(navGroup)
            } else {
                slot.addView(navGroup)
                slot.addView(divider)
                slot.addView(appDeckGroup)
            }
        } else {
            slotFor(navPos).addView(navGroup)
            slotFor(deckPos).addView(appDeckGroup)
        }

        // Align App Drawer directly above wherever the App Deck lives
        val drawerLp = appDrawer.layoutParams as? FrameLayout.LayoutParams
        if (drawerLp != null) {
            drawerLp.gravity = when (deckPos) {
                PrefsStore.POS_CENTER -> Gravity.BOTTOM or Gravity.CENTER_HORIZONTAL
                PrefsStore.POS_RIGHT -> Gravity.BOTTOM or Gravity.END
                else -> Gravity.BOTTOM or Gravity.START
            }
            drawerLp.marginStart = if (deckPos == PrefsStore.POS_LEFT) dp(12) else 0
            drawerLp.marginEnd = if (deckPos == PrefsStore.POS_RIGHT) dp(12) else 0
            appDrawer.layoutParams = drawerLp
        }

        // Highlight active pills in Quick Settings
        val activeColor = getColor(R.color.accent)
        val idleColor = 0xFF22304D.toInt()
        btnNavLeft.setBackgroundColor(if (navPos == PrefsStore.POS_LEFT) activeColor else idleColor)
        btnNavCenter.setBackgroundColor(if (navPos == PrefsStore.POS_CENTER) activeColor else idleColor)
        btnNavRight.setBackgroundColor(if (navPos == PrefsStore.POS_RIGHT) activeColor else idleColor)
        btnDeckLeft.setBackgroundColor(if (deckPos == PrefsStore.POS_LEFT) activeColor else idleColor)
        btnDeckCenter.setBackgroundColor(if (deckPos == PrefsStore.POS_CENTER) activeColor else idleColor)
        btnDeckRight.setBackgroundColor(if (deckPos == PrefsStore.POS_RIGHT) activeColor else idleColor)
    }

    private fun refreshAll() {
        allApps = AppRepository.loadApps(this, force = true)
        refreshDesktop()
        filterDrawer(searchApps.text?.toString().orEmpty())
        refreshTaskbar()
        onNotificationsChanged(DexNotificationListener.getNotifications())
    }

    private fun refreshDesktop() {
        val pinned = prefs.desktopPinned
        val apps = pinned.mapNotNull { pkg -> allApps.firstOrNull { it.packageName == pkg } }
        desktopAdapter.submit(apps)
        desktopIcons.post { layoutDesktopGrid() }
    }

    private fun filterDrawer(query: String) {
        val q = query.trim().lowercase(Locale.getDefault())
        val filtered = if (q.isEmpty()) allApps else allApps.filter {
            it.label.lowercase(Locale.getDefault()).contains(q) || it.packageName.lowercase(Locale.getDefault()).contains(q)
        }
        drawerAdapter.submit(filtered)
        appCount.text = "${filtered.size}"
    }

    private fun refreshTaskbar() {
        taskbarPinned.removeAllViews()
        taskbarRecent.removeAllViews()

        val pinned = prefs.taskbarPinned.mapNotNull { pkg -> allApps.firstOrNull { it.packageName == pkg } }
        val recentPkgs = FreeformLauncher.recentLaunched().filter { r -> pinned.none { it.packageName == r } }
        val recent = recentPkgs.mapNotNull { pkg -> allApps.firstOrNull { it.packageName == pkg } }

        val inflater = LayoutInflater.from(this)
        pinned.forEach { app ->
            taskbarPinned.addView(createTaskbarIcon(inflater, taskbarPinned, app, running = false, pinnedSlot = true))
        }
        recent.forEach { app ->
            taskbarRecent.addView(createTaskbarIcon(inflater, taskbarRecent, app, running = true, pinnedSlot = false))
        }
        taskbarDividerRecent.visibility = if (recent.isEmpty()) View.GONE else View.VISIBLE
    }

    private fun createTaskbarIcon(inflater: LayoutInflater, parent: ViewGroup, app: AppEntry, running: Boolean, pinnedSlot: Boolean): View {
        val v = inflater.inflate(R.layout.item_taskbar_icon, parent, false)
        v.findViewById<ImageView>(R.id.icon).setImageDrawable(app.icon)
        v.findViewById<View>(R.id.runningDot).visibility = if (running) View.VISIBLE else View.GONE
        v.setOnClickListener { launchApp(app, prefs.defaultFreeform) }
        v.setOnLongClickListener {
            showAppMenu(it, app, fromDesktop = false)
            true
        }
        v.setOnGenericMotionListener { view, event ->
            if (event.action == MotionEvent.ACTION_BUTTON_PRESS && event.isButtonPressed(MotionEvent.BUTTON_SECONDARY)) {
                showAppMenu(view, app, fromDesktop = false)
                true
            } else false
        }
        v.contentDescription = app.label
        return v
    }

    private fun showAppMenu(anchor: View, app: AppEntry, fromDesktop: Boolean) {
        val menu = PopupMenu(this, anchor)
        menu.menu.add("Open Floating Window")
        menu.menu.add("Open Fullscreen")
        val isDesktopPinned = prefs.desktopPinned.contains(app.packageName)
        val isTaskbarPinned = prefs.taskbarPinned.contains(app.packageName)
        menu.menu.add(if (isTaskbarPinned) "Unpin from Taskbar" else "Pin to Taskbar")
        if (fromDesktop) {
            menu.menu.add(if (isDesktopPinned) "Remove from Desktop" else "Pin to Desktop")
        } else {
            menu.menu.add(if (isDesktopPinned) "Unpin from Desktop" else "Pin to Desktop")
        }
        menu.setOnMenuItemClickListener { item ->
            when (item.title.toString()) {
                "Open Floating Window" -> launchApp(app, freeform = true)
                "Open Fullscreen" -> launchApp(app, freeform = false)
                "Pin to Taskbar" -> { prefs.pinTaskbar(app.packageName); refreshTaskbar() }
                "Unpin from Taskbar" -> { prefs.unpinTaskbar(app.packageName); refreshTaskbar() }
                "Pin to Desktop" -> { prefs.pinDesktop(app.packageName); refreshDesktop() }
                "Remove from Desktop", "Unpin from Desktop" -> { prefs.unpinDesktop(app.packageName); refreshDesktop() }
            }
            true
        }
        menu.show()
    }

    private fun launchApp(app: AppEntry, freeform: Boolean) {
        closePanels()
        FreeformLauncher.launch(this, app, display?.displayId ?: 0, freeform)
        handler.postDelayed({ refreshTaskbar() }, 350)
    }

    private fun launchPackageName(packageName: String, freeform: Boolean) {
        val app = allApps.firstOrNull { it.packageName == packageName }
        if (app != null) {
            launchApp(app, freeform)
        } else {
            FreeformLauncher.launchPackage(this, packageName, null, display?.displayId ?: 0, freeform)
            handler.postDelayed({ refreshTaskbar() }, 350)
        }
    }

    private fun launchIntent(intent: Intent, freeform: Boolean) {
        try {
            val opts = android.app.ActivityOptions.makeBasic()
            opts.launchDisplayId = display?.displayId ?: 0
            if (freeform) {
                // Best effort: let system decide or default; settings usually opens fine.
                try {
                    val m = android.app.ActivityOptions::class.java.getMethod("setLaunchWindowingMode", Int::class.javaPrimitiveType)
                    m.invoke(opts, 5)
                } catch (_: Throwable) {}
            }
            intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            startActivity(intent, opts.toBundle())
        } catch (_: Throwable) {
            try { startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) } catch (_: Throwable) {
                Toast.makeText(this, "Unable to open", Toast.LENGTH_SHORT).show()
            }
        }
    }

    private fun openDownloads() {
        // Try system downloads UI first, then file manager
        val intents = listOf(
            Intent(DownloadManager.ACTION_VIEW_DOWNLOADS),
            Intent(Intent.ACTION_VIEW).setType("resource/folder"),
            Intent(Intent.ACTION_VIEW).setDataAndType(Uri.parse("content://com.android.externalstorage.documents/root/primary%3ADownload"), "vnd.android.document/root")
        )
        for (i in intents) {
            try {
                i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                startActivity(i)
                return
            } catch (_: Throwable) {}
        }
        Toast.makeText(this, "No downloads app found", Toast.LENGTH_SHORT).show()
    }

    private fun exportUrisToPc(uris: List<Uri>) {
        Toast.makeText(this, "Sending ${uris.size} file(s) to PC...", Toast.LENGTH_SHORT).show()
        ioExecutor.execute {
            val result = ToPcExporter.exportUris(applicationContext, uris)
            runOnUiThread {
                val msg = when {
                    result.successCount <= 0 -> "Failed to send to PC"
                    result.successCount == 1 -> "Sent to PC: ${result.lastFilename ?: "file"}"
                    else -> "Sent ${result.successCount} files to PC (Download/ToPC)"
                }
                Toast.makeText(this, msg, Toast.LENGTH_LONG).show()
            }
        }
    }

    private fun togglePanel(panel: View) {
        val wasVisible = panel.visibility == View.VISIBLE
        closePanels()
        if (!wasVisible) {
            panel.visibility = View.VISIBLE
            panelScrim.visibility = View.VISIBLE
            if (panel == appDrawer) {
                searchApps.setText("")
                searchApps.requestFocus()
            }
        }
    }

    private fun closePanels(): Boolean {
        val any = appDrawer.visibility == View.VISIBLE || quickPanel.visibility == View.VISIBLE || notificationPanel.visibility == View.VISIBLE
        appDrawer.visibility = View.GONE
        quickPanel.visibility = View.GONE
        notificationPanel.visibility = View.GONE
        panelScrim.visibility = View.GONE
        hideKeyboard()
        return any
    }

    private fun hideKeyboard() {
        val imm = getSystemService(Context.INPUT_METHOD_SERVICE) as InputMethodManager
        imm.hideSoftInputFromWindow(searchApps.windowToken, 0)
    }

    private fun updateClock() {
        val now = Date()
        clockText.text = timeFormat.format(now)
        dateText.text = dateFormat.format(now)
    }

    private fun updateWifi() {
        try {
            val cm = getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
            val network = cm.activeNetwork
            val caps = cm.getNetworkCapabilities(network)
            val wifi = caps?.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) == true
            wifiIcon.alpha = if (wifi) 1.0f else 0.35f
        } catch (_: Throwable) {
            wifiIcon.alpha = 0.5f
        }
    }

    private fun updateLaunchModeLabel() {
        launchModeValue.text = if (switchFreeform.isChecked) "Floating" else "Fullscreen"
    }

    private fun hideSystemBars() {
        WindowCompat.setDecorFitsSystemWindows(window, false)
        val controller = WindowInsetsControllerCompat(window, window.decorView)
        controller.hide(WindowInsetsCompat.Type.systemBars())
        controller.systemBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
    }

    private fun dp(value: Int): Int = (value * resources.displayMetrics.density).toInt()

    // --- Adapters ---

    private class DesktopIconAdapter(
        private val onClick: (AppEntry) -> Unit,
        private val onMenu: (View, AppEntry) -> Unit
    ) : RecyclerView.Adapter<DesktopIconVH>() {
        private val items = mutableListOf<AppEntry>()
        fun submit(list: List<AppEntry>) {
            items.clear()
            items.addAll(list)
            notifyDataSetChanged()
        }
        override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): DesktopIconVH {
            val v = LayoutInflater.from(parent.context).inflate(R.layout.item_desktop_icon, parent, false)
            return DesktopIconVH(v)
        }
        override fun getItemCount(): Int = items.size
        override fun onBindViewHolder(holder: DesktopIconVH, position: Int) = holder.bind(items[position], onClick, onMenu)
    }

    private class DesktopIconVH(itemView: View) : RecyclerView.ViewHolder(itemView) {
        private val icon: ImageView = itemView.findViewById(R.id.icon)
        private val label: TextView = itemView.findViewById(R.id.label)
        fun bind(app: AppEntry, onClick: (AppEntry) -> Unit, onMenu: (View, AppEntry) -> Unit) {
            icon.setImageDrawable(app.icon)
            label.text = app.label
            itemView.setOnClickListener { onClick(app) }
            itemView.setOnLongClickListener { onMenu(it, app); true }
            itemView.setOnGenericMotionListener { v, event ->
                if (event.action == MotionEvent.ACTION_BUTTON_PRESS && event.isButtonPressed(MotionEvent.BUTTON_SECONDARY)) {
                    onMenu(v, app); true
                } else false
            }
        }
    }

    private class DrawerIconAdapter(
        private val onClick: (AppEntry) -> Unit,
        private val onMenu: (View, AppEntry) -> Unit
    ) : RecyclerView.Adapter<DrawerIconVH>() {
        private val items = mutableListOf<AppEntry>()
        fun submit(list: List<AppEntry>) {
            items.clear()
            items.addAll(list)
            notifyDataSetChanged()
        }
        override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): DrawerIconVH {
            val v = LayoutInflater.from(parent.context).inflate(R.layout.item_drawer_icon, parent, false)
            return DrawerIconVH(v)
        }
        override fun getItemCount(): Int = items.size
        override fun onBindViewHolder(holder: DrawerIconVH, position: Int) = holder.bind(items[position], onClick, onMenu)
    }

    private class DrawerIconVH(itemView: View) : RecyclerView.ViewHolder(itemView) {
        private val icon: ImageView = itemView.findViewById(R.id.icon)
        private val label: TextView = itemView.findViewById(R.id.label)
        fun bind(app: AppEntry, onClick: (AppEntry) -> Unit, onMenu: (View, AppEntry) -> Unit) {
            icon.setImageDrawable(app.icon)
            label.text = app.label
            itemView.setOnClickListener { onClick(app) }
            itemView.setOnLongClickListener { onMenu(it, app); true }
            itemView.setOnGenericMotionListener { v, event ->
                if (event.action == MotionEvent.ACTION_BUTTON_PRESS && event.isButtonPressed(MotionEvent.BUTTON_SECONDARY)) {
                    onMenu(v, app); true
                } else false
            }
        }
    }

    private class NotificationAdapter(
        private val onClick: (DexNotif) -> Unit
    ) : RecyclerView.Adapter<NotifVH>() {
        private val items = mutableListOf<DexNotif>()
        fun submit(list: List<DexNotif>) {
            items.clear()
            items.addAll(list)
            notifyDataSetChanged()
        }
        override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): NotifVH {
            val v = LayoutInflater.from(parent.context).inflate(R.layout.item_notification, parent, false)
            return NotifVH(v)
        }
        override fun getItemCount(): Int = items.size
        override fun onBindViewHolder(holder: NotifVH, position: Int) = holder.bind(items[position], onClick)
    }

    private class NotifVH(itemView: View) : RecyclerView.ViewHolder(itemView) {
        private val app: TextView = itemView.findViewById(R.id.notifApp)
        private val title: TextView = itemView.findViewById(R.id.notifTitle)
        private val text: TextView = itemView.findViewById(R.id.notifText)
        fun bind(n: DexNotif, onClick: (DexNotif) -> Unit) {
            app.text = n.appName
            title.text = n.title.ifBlank { n.appName }
            title.visibility = if (n.title.isBlank()) View.GONE else View.VISIBLE
            text.text = n.text
            text.visibility = if (n.text.isBlank()) View.GONE else View.VISIBLE
            itemView.setOnClickListener { onClick(n) }
        }
    }

    private class GridSpacingDecoration : RecyclerView.ItemDecoration() {
        override fun getItemOffsets(outRect: Rect, view: View, parent: RecyclerView, state: RecyclerView.State) {
            outRect.set(6, 6, 6, 6)
        }
    }
}
