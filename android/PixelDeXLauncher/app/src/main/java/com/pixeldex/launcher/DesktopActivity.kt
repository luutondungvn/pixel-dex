package com.pixeldex.launcher

import android.app.DownloadManager
import android.bluetooth.BluetoothAdapter
import android.bluetooth.BluetoothManager
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.graphics.Rect
import android.media.AudioManager
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.net.Uri
import android.net.wifi.WifiManager
import android.os.BatteryManager
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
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
import androidx.activity.OnBackPressedCallback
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
    private lateinit var rootView: FrameLayout
    private lateinit var desktopArea: FrameLayout
    private lateinit var desktopIcons: RecyclerView
    private lateinit var panelScrim: View
    private lateinit var taskbar: LinearLayout
    private lateinit var taskbarTopLine: View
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
    private lateinit var btnThemeM3: TextView
    private lateinit var btnThemeGlass: TextView
    private lateinit var btnModeDark: TextView
    private lateinit var btnModeLight: TextView
    private lateinit var btnOpenSettings: TextView
    private lateinit var btnOpenDownloads: TextView
    private lateinit var btnClearNotifs: TextView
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
    private lateinit var bluetoothIcon: ImageView
    private lateinit var switchFreeform: Switch
    private lateinit var switchWifi: Switch
    private lateinit var wifiStatusText: TextView
    private lateinit var btnWifiSettings: TextView
    private lateinit var switchBluetooth: Switch
    private lateinit var bluetoothStatusText: TextView
    private lateinit var btnBluetoothSettings: TextView
    private lateinit var btnImeMode: TextView
    private lateinit var btnImeEn: TextView
    private lateinit var btnImeVi: TextView
    private lateinit var launchModeValue: TextView
    private lateinit var volumeSeek: SeekBar

    private val handler = Handler(Looper.getMainLooper())
    private val ioExecutor = Executors.newSingleThreadExecutor()

    private var allApps: List<AppEntry> = emptyList()
    private var desktopResumed: Boolean = false
    private var updatingWifiSwitch = false
    private var updatingBluetoothSwitch = false
    private var wifiOffConfirmUntil = 0L
    private var lastMaximizeRequestAt = 0L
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

    private val themeSyncReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context?, intent: Intent?) {
            if (intent?.action != ACTION_SET_THEME) return
            val theme = intent.getStringExtra("theme")
            val mode = intent.getStringExtra("mode")
            if (!theme.isNullOrBlank()) prefs.uiTheme = theme
            if (!mode.isNullOrBlank()) prefs.uiDarkMode = mode != "light"
            applyUiTheme()
        }
    }

    private val wifiStateReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context?, intent: Intent?) {
            if (intent?.action != DexBridge.ACTION_WIFI_STATE) return
            val enabled = intent.getStringExtra("enabled") == "true"
            val ssid = intent.getStringExtra("ssid").orEmpty()
            val warn = intent.getStringExtra("warn").orEmpty()
            wifiIcon.alpha = if (enabled) 1.0f else 0.35f
            wifiStatusText.text = when {
                !enabled -> "Off"
                ssid.isNotBlank() -> ssid
                else -> "On"
            }
            updatingWifiSwitch = true
            switchWifi.isChecked = enabled
            updatingWifiSwitch = false
            if (warn == "wireless_active") {
                wifiOffConfirmUntil = SystemClock.uptimeMillis() + 6000L
                Toast.makeText(
                    this@DesktopActivity,
                    "Wireless DeX active — tap Wi-Fi switch again within 6s to turn off Wi-Fi",
                    Toast.LENGTH_LONG
                ).show()
            }
        }
    }

    private val bluetoothStateReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context?, intent: Intent?) {
            if (intent?.action != DexBridge.ACTION_BLUETOOTH_STATE) return
            val enabled = intent.getStringExtra("enabled") == "true"
            val connected = intent.getStringExtra("connected") == "true"
            val device = intent.getStringExtra("device").orEmpty()
            bluetoothIcon.alpha = if (connected) 1.0f else if (enabled) 0.78f else 0.35f
            bluetoothStatusText.text = when {
                !enabled -> "Off"
                device.isNotBlank() -> device
                connected -> "Connected"
                else -> "On"
            }
            updatingBluetoothSwitch = true
            switchBluetooth.isChecked = enabled
            updatingBluetoothSwitch = false
        }
    }

    private val tasksUpdatedReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context?, intent: Intent?) {
            if (intent?.action != DexBridge.ACTION_TASKS_UPDATED) return
            val pkgs = intent.getStringExtra("packages").orEmpty()
                .split(",")
                .map { it.trim() }
                .filter { it.isNotEmpty() }
            FreeformLauncher.syncRecent(pkgs)
            refreshTaskbar()
        }
    }

    private val windowsSyncReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context?, intent: Intent?) {
            if (intent?.action != DexBridge.ACTION_WINDOWS_SYNC) return
            val raw = intent.getStringExtra("windows").orEmpty()
            DexNavOverlay.handleWindowsSync(applicationContext, raw)
        }
    }

    private val imeModeReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context?, intent: Intent?) {
            if (intent?.action != DexBridge.ACTION_IME_MODE_CHANGED) return
            val mode = intent.getStringExtra("mode")
            if (!mode.isNullOrBlank()) prefs.imeMode = mode
            updateImeUi()
        }
    }

    private val wifiManagerReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context?, intent: Intent?) {
            if (intent?.action != WifiManager.WIFI_STATE_CHANGED_ACTION) return
            updateWifi()
            DexBridge.requestWifiStatus()
        }
    }

    private val bluetoothAdapterReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context?, intent: Intent?) {
            when (intent?.action) {
                BluetoothAdapter.ACTION_STATE_CHANGED,
                BluetoothAdapter.ACTION_CONNECTION_STATE_CHANGED -> {
                    updateBluetooth()
                    DexBridge.requestBluetoothStatus()
                }
            }
        }
    }

    private val packageChangeReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context?, intent: Intent?) {
            when (intent?.action) {
                Intent.ACTION_PACKAGE_ADDED, Intent.ACTION_PACKAGE_REMOVED -> {
                    AppRepository.invalidate()
                    refreshAll(forceApps = true)
                }
            }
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
        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                closePanels()
            }
        })
        pinTaskbarIfSecondaryDisplay()
        applyUiTheme()
        DexNavOverlay.onAppsChanged = { runOnUiThread { refreshTaskbar() } }
        DexAccessibilityService.onAppsUpdated = { runOnUiThread { refreshTaskbar() } }
        rootView.addOnLayoutChangeListener { _, _, _, _, _, _, _, _, _ ->
            val dId = display?.displayId ?: 0
            if (dId > 0) {
                val realW = FreeformLauncher.displayRealSize(this, dId).first
                val w = rootView.width
                if (w > 0 && w < (realW * 0.95f).toInt() &&
                    SystemClock.uptimeMillis() - lastMaximizeRequestAt > 2000L
                ) {
                    lastMaximizeRequestAt = SystemClock.uptimeMillis()
                    DexBridge.maximizeDesktop(dId)
                }
            }
        }
        refreshAll(forceApps = true)
        registerLiveReceivers()
        DexNotificationListener.register(this)
    }

    private fun pinTaskbarIfSecondaryDisplay() {
        val dId = display?.displayId ?: 0
        if (dId > 0) {
            val pinned = DexNavOverlay.attachPinnedTaskbar(this, dId, taskbar)
            if (pinned) {
                taskbarTopLine.visibility = View.GONE
            }
        }
    }

    private fun registerLiveReceivers() {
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
        try {
            registerReceiver(
                themeSyncReceiver,
                IntentFilter(ACTION_SET_THEME),
                Context.RECEIVER_EXPORTED
            )
        } catch (_: Throwable) {}
        try {
            registerReceiver(
                wifiStateReceiver,
                IntentFilter(DexBridge.ACTION_WIFI_STATE),
                Context.RECEIVER_EXPORTED
            )
        } catch (_: Throwable) {}
        try {
            registerReceiver(
                bluetoothStateReceiver,
                IntentFilter(DexBridge.ACTION_BLUETOOTH_STATE),
                Context.RECEIVER_EXPORTED
            )
        } catch (_: Throwable) {}
        try {
            registerReceiver(
                tasksUpdatedReceiver,
                IntentFilter(DexBridge.ACTION_TASKS_UPDATED),
                Context.RECEIVER_EXPORTED
            )
        } catch (_: Throwable) {}
        try {
            registerReceiver(
                windowsSyncReceiver,
                IntentFilter(DexBridge.ACTION_WINDOWS_SYNC),
                Context.RECEIVER_EXPORTED
            )
        } catch (_: Throwable) {}
        try {
            registerReceiver(
                imeModeReceiver,
                IntentFilter(DexBridge.ACTION_IME_MODE_CHANGED),
                Context.RECEIVER_EXPORTED
            )
        } catch (_: Throwable) {}
        try {
            registerReceiver(
                wifiManagerReceiver,
                IntentFilter(WifiManager.WIFI_STATE_CHANGED_ACTION)
            )
        } catch (_: Throwable) {}
        try {
            val btFilter = IntentFilter().apply {
                addAction(BluetoothAdapter.ACTION_STATE_CHANGED)
                addAction(BluetoothAdapter.ACTION_CONNECTION_STATE_CHANGED)
            }
            registerReceiver(bluetoothAdapterReceiver, btFilter)
        } catch (_: Throwable) {}
        try {
            val pkgFilter = IntentFilter().apply {
                addAction(Intent.ACTION_PACKAGE_ADDED)
                addAction(Intent.ACTION_PACKAGE_REMOVED)
                addDataScheme("package")
            }
            registerReceiver(packageChangeReceiver, pkgFilter)
        } catch (_: Throwable) {}
    }

    override fun onResume() {
        super.onResume()
        desktopResumed = true
        DexNavOverlay.hideRecentsPopup()
        pinTaskbarIfSecondaryDisplay()
        hideSystemBars()
        refreshAll(forceApps = false)
        updateWifi()
        updateBluetooth()
        DexAccessibilityService.requestWindowSync()
        DexBridge.requestWifiStatus()
        DexBridge.requestBluetoothStatus()
    }

    override fun onPause() {
        super.onPause()
        desktopResumed = false
    }

    override fun onStop() {
        super.onStop()
    }

    override fun onDestroy() {
        super.onDestroy()
        handler.removeCallbacks(clockTicker)
        try { unregisterReceiver(batteryReceiver) } catch (_: Throwable) {}
        try { unregisterReceiver(timeReceiver) } catch (_: Throwable) {}
        try { unregisterReceiver(themeSyncReceiver) } catch (_: Throwable) {}
        try { unregisterReceiver(wifiStateReceiver) } catch (_: Throwable) {}
        try { unregisterReceiver(bluetoothStateReceiver) } catch (_: Throwable) {}
        try { unregisterReceiver(tasksUpdatedReceiver) } catch (_: Throwable) {}
        try { unregisterReceiver(windowsSyncReceiver) } catch (_: Throwable) {}
        try { unregisterReceiver(imeModeReceiver) } catch (_: Throwable) {}
        try { unregisterReceiver(wifiManagerReceiver) } catch (_: Throwable) {}
        try { unregisterReceiver(bluetoothAdapterReceiver) } catch (_: Throwable) {}
        try { unregisterReceiver(packageChangeReceiver) } catch (_: Throwable) {}
        DexNavOverlay.onAppsChanged = null
        DexAccessibilityService.onAppsUpdated = null
        DexNavOverlay.detach()
        DexNotificationListener.unregister(this)
        ioExecutor.shutdown()
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus) hideSystemBars()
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
        rootView = findViewById(R.id.root)
        desktopArea = findViewById(R.id.desktopArea)
        desktopIcons = findViewById(R.id.desktopIcons)
        panelScrim = findViewById(R.id.panelScrim)
        taskbar = findViewById(R.id.taskbar)
        taskbarTopLine = findViewById(R.id.taskbarTopLine)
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
        btnThemeM3 = findViewById(R.id.btnThemeM3)
        btnThemeGlass = findViewById(R.id.btnThemeGlass)
        btnModeDark = findViewById(R.id.btnModeDark)
        btnModeLight = findViewById(R.id.btnModeLight)
        btnOpenSettings = findViewById(R.id.btnOpenSettings)
        btnOpenDownloads = findViewById(R.id.btnOpenDownloads)
        btnClearNotifs = findViewById(R.id.btnClearNotifs)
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
        bluetoothIcon = findViewById(R.id.bluetoothIcon)
        switchFreeform = findViewById(R.id.switchFreeform)
        switchWifi = findViewById(R.id.switchWifi)
        wifiStatusText = findViewById(R.id.wifiStatusText)
        btnWifiSettings = findViewById(R.id.btnWifiSettings)
        switchBluetooth = findViewById(R.id.switchBluetooth)
        bluetoothStatusText = findViewById(R.id.bluetoothStatusText)
        btnBluetoothSettings = findViewById(R.id.btnBluetoothSettings)
        btnImeMode = findViewById(R.id.btnImeMode)
        btnImeEn = findViewById(R.id.btnImeEn)
        btnImeVi = findViewById(R.id.btnImeVi)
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
        val rowHeightPx = dp(116)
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

        switchWifi.setOnCheckedChangeListener { _, isChecked ->
            if (updatingWifiSwitch) return@setOnCheckedChangeListener
            var force = false
            if (!isChecked) {
                if (SystemClock.uptimeMillis() <= wifiOffConfirmUntil) {
                    force = true
                    wifiOffConfirmUntil = 0L
                }
            } else {
                wifiOffConfirmUntil = 0L
            }
            DexBridge.toggleWifi(isChecked, force)
        }
        btnWifiSettings.setOnClickListener {
            closePanels()
            openWifiSettings()
        }
        switchBluetooth.setOnCheckedChangeListener { _, isChecked ->
            if (updatingBluetoothSwitch) return@setOnCheckedChangeListener
            DexBridge.toggleBluetooth(isChecked)
        }
        btnBluetoothSettings.setOnClickListener {
            closePanels()
            openBluetoothSettings()
        }
        btnImeMode.setOnClickListener {
            val next = if (prefs.imeMode == PrefsStore.IME_VI) PrefsStore.IME_EN else PrefsStore.IME_VI
            setImeMode(next)
        }
        btnImeEn.setOnClickListener { setImeMode(PrefsStore.IME_EN) }
        btnImeVi.setOnClickListener { setImeMode(PrefsStore.IME_VI) }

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

        btnOpenSettings.setOnClickListener {
            closePanels()
            launchIntent(Intent(Settings.ACTION_SETTINGS), freeform = true)
        }
        btnOpenDownloads.setOnClickListener {
            closePanels()
            openDownloads()
        }

        btnThemeM3.setOnClickListener { setUiTheme(PrefsStore.THEME_MATERIAL_YOU) }
        btnThemeGlass.setOnClickListener { setUiTheme(PrefsStore.THEME_LIQUID_GLASS) }
        btnModeDark.setOnClickListener { setUiDarkMode(true) }
        btnModeLight.setOnClickListener { setUiDarkMode(false) }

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
            DexNavOverlay.hideRecentsPopup()
            if (closePanels()) return@setOnClickListener
            if (desktopResumed) return@setOnClickListener
            if (!DexAccessibilityService.goBack()) {
                FreeformLauncher.bringDesktopHome(this, display?.displayId ?: 0)
            }
        }
        findViewById<ImageButton>(R.id.btnNavHome).setOnClickListener {
            DexNavOverlay.hideRecentsPopup()
            closePanels()
            FreeformLauncher.bringDesktopHome(this, display?.displayId ?: 0)
        }
        val recentsBtn = findViewById<ImageButton>(R.id.btnNavRecents)
        recentsBtn.setOnClickListener { anchor ->
            closePanels()
            val dId = display?.displayId ?: 0
            if (DexNavOverlay.isPinned()) {
                DexNavOverlay.toggleRecentsPopup(this, dId)
            } else {
                val recent = FreeformLauncher.recentLaunched()
                    .mapNotNull { pkg -> allApps.firstOrNull { it.packageName == pkg } }
                if (recent.isEmpty()) {
                    Toast.makeText(this, "No recent apps yet", Toast.LENGTH_SHORT).show()
                } else {
                    val menu = PopupMenu(this, anchor)
                    recent.forEachIndexed { idx, app -> menu.menu.add(0, idx, idx, app.label) }
                    menu.setOnMenuItemClickListener { item ->
                        recent.getOrNull(item.itemId)?.let { launchApp(it, prefs.defaultFreeform) }
                        true
                    }
                    menu.show()
                }
            }
        }
        recentsBtn.setOnLongClickListener { view ->
            showRecentsActionsMenu(view)
        }
        recentsBtn.setOnGenericMotionListener { view, event ->
            if (event.action == MotionEvent.ACTION_BUTTON_PRESS &&
                event.isButtonPressed(MotionEvent.BUTTON_SECONDARY)
            ) {
                showRecentsActionsMenu(view)
            } else false
        }

        bluetoothIcon.setOnClickListener {
            togglePanel(quickPanel)
            DexBridge.requestBluetoothStatus()
        }
        bluetoothIcon.setOnLongClickListener {
            closePanels()
            openBluetoothSettings()
            true
        }
        bluetoothIcon.setOnGenericMotionListener { _, event ->
            if (event.action == MotionEvent.ACTION_BUTTON_PRESS &&
                event.isButtonPressed(MotionEvent.BUTTON_SECONDARY)
            ) {
                closePanels()
                openBluetoothSettings()
                true
            } else false
        }

        wifiIcon.setOnClickListener {
            togglePanel(quickPanel)
            DexBridge.requestWifiStatus()
        }
        wifiIcon.setOnLongClickListener {
            closePanels()
            openWifiSettings()
            true
        }
        wifiIcon.setOnGenericMotionListener { _, event ->
            if (event.action == MotionEvent.ACTION_BUTTON_PRESS &&
                event.isButtonPressed(MotionEvent.BUTTON_SECONDARY)
            ) {
                closePanels()
                openWifiSettings()
                true
            } else false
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

    private fun setUiTheme(theme: String) {
        prefs.uiTheme = theme
        applyUiTheme()
    }

    private fun setUiDarkMode(dark: Boolean) {
        prefs.uiDarkMode = dark
        applyUiTheme()
    }

    private fun setImeMode(mode: String) {
        prefs.imeMode = mode
        updateImeUi()
        sendBroadcast(
            Intent(DexBridge.ACTION_IME_MODE_CHANGED)
                .setPackage(packageName)
                .putExtra("mode", mode)
        )
        val label = if (mode == PrefsStore.IME_VI) "Keyboard: Tiếng Việt (Telex)" else "Keyboard: English"
        Toast.makeText(this, label, Toast.LENGTH_SHORT).show()
    }

    private fun updateImeUi() {
        val p = DexThemeStyler.palette(this, prefs.uiTheme, prefs.uiDarkMode)
        val isVi = prefs.imeMode == PrefsStore.IME_VI
        btnImeMode.text = if (isVi) "VI" else "EN"
        btnImeMode.background = DexThemeStyler.pillDrawable(
            if (isVi) p.pillActiveBg else p.pillIdleBg,
            dp(8).toFloat(),
            if (isVi) p.accent else p.hairline,
            dp(1).coerceAtLeast(1)
        )
        btnImeMode.setTextColor(if (isVi) p.pillActiveText else p.textPrimary)
        styleSegmented(btnImeEn, !isVi, p)
        styleSegmented(btnImeVi, isVi, p)
    }

    private fun applyUiTheme() {
        val p = DexThemeStyler.palette(this, prefs.uiTheme, prefs.uiDarkMode)
        val strokePx = dp(1).coerceAtLeast(1)

        // Wallpaper ground
        rootView.background = DexThemeStyler.desktopBackground(p)

        // Taskbar: Floating capsule glass bar in Liquid Glass vs docked M3 tonal bar in Material You
        val tbLp = taskbar.layoutParams as? FrameLayout.LayoutParams
        if (tbLp != null) {
            if (p.isGlass) {
                tbLp.marginStart = dp(14)
                tbLp.marginEnd = dp(14)
                tbLp.bottomMargin = dp(10)
            } else {
                tbLp.marginStart = 0
                tbLp.marginEnd = 0
                tbLp.bottomMargin = 0
            }
            taskbar.layoutParams = tbLp
        }
        taskbar.background = DexThemeStyler.chromeSurface(
            p,
            radiusPx = if (p.isGlass) dp(28).toFloat() else 0f,
            isTaskbar = true,
            strokePx = if (p.isGlass) strokePx else 0
        )
        taskbar.elevation = if (p.isGlass) dp(14).toFloat() else dp(4).toFloat()
        taskbarTopLine.visibility = if (p.isGlass || DexNavOverlay.isPinned()) View.GONE else View.VISIBLE
        taskbarTopLine.setBackgroundColor(p.hairline)

        // Floating Chrome Panels (App Drawer, Quick Settings, Notifications)
        val panelRadius = dp(if (p.isGlass) 24 else 28).toFloat()
        val panelBg = { DexThemeStyler.chromeSurface(p, panelRadius, isTaskbar = false, strokePx = strokePx) }
        appDrawer.background = panelBg()
        quickPanel.background = panelBg()
        notificationPanel.background = panelBg()

        // Search bar & secondary action buttons
        searchApps.background = DexThemeStyler.pillDrawable(p.inputBg, dp(if (p.isGlass) 14 else 24).toFloat(), p.hairline, strokePx)
        searchApps.setTextColor(p.textPrimary)
        searchApps.setHintTextColor(p.textSecondary)

        val actionRadius = dp(if (p.isGlass) 12 else 20).toFloat()
        btnOpenSettings.background = DexThemeStyler.pillDrawable(p.pillIdleBg, actionRadius)
        btnOpenSettings.setTextColor(p.textPrimary)
        btnOpenDownloads.background = DexThemeStyler.pillDrawable(p.pillIdleBg, actionRadius)
        btnOpenDownloads.setTextColor(p.textPrimary)
        btnWifiSettings.background = DexThemeStyler.pillDrawable(p.pillIdleBg, actionRadius)
        btnWifiSettings.setTextColor(p.textPrimary)
        btnBluetoothSettings.background = DexThemeStyler.pillDrawable(p.pillIdleBg, actionRadius)
        btnBluetoothSettings.setTextColor(p.textPrimary)

        // Recolor panel texts & icons for Dark/Light WCAG AA contrast
        recolorPanelTexts(appDrawer, p)
        recolorPanelTexts(quickPanel, p)
        recolorPanelTexts(notificationPanel, p)
        wifiStatusText.setTextColor(p.textSecondary)
        bluetoothStatusText.setTextColor(p.textSecondary)
        launchModeValue.setTextColor(p.accent)
        btnClearNotifs.setTextColor(p.accent)
        appCount.setTextColor(p.textSecondary)
        notifEmpty.setTextColor(p.textSecondary)
        clockText.setTextColor(p.textPrimary)
        dateText.setTextColor(p.textSecondary)
        batteryText.setTextColor(p.textPrimary)
        wifiIcon.setColorFilter(p.iconTint)
        bluetoothIcon.setColorFilter(p.iconTint)

        // Tint monochrome taskbar icons (look up inside taskbar so it works when pinned as overlay)
        listOf(
            R.id.btnApps, R.id.btnNavBack, R.id.btnNavHome, R.id.btnNavRecents,
            R.id.btnSendToPc, R.id.btnQuickSettings, R.id.btnNotifications
        ).forEach { id ->
            taskbar.findViewById<ImageButton>(id)?.setColorFilter(p.iconTint)
        }

        // Update adapters so desktop icons, drawer labels, and notification cards match Dark/Light & theme
        if (::desktopAdapter.isInitialized) desktopAdapter.updatePalette(p)
        if (::drawerAdapter.isInitialized) drawerAdapter.updatePalette(p)
        if (::notifAdapter.isInitialized) notifAdapter.updatePalette(p)

        // Update segmented pills (UI Style, Appearance, Nav & Deck positions)
        styleSegmented(btnThemeM3, !p.isGlass, p)
        styleSegmented(btnThemeGlass, p.isGlass, p)
        styleSegmented(btnModeDark, p.isDark, p)
        styleSegmented(btnModeLight, !p.isDark, p)
        applyTaskbarLayout()
        updateImeUi()
        DexNavOverlay.refreshTheme(this)
    }

    private fun styleSegmented(tv: TextView, active: Boolean, p: DexPalette) {
        val r = dp(if (p.isGlass) 10 else 18).toFloat()
        tv.background = DexThemeStyler.pillDrawable(if (active) p.pillActiveBg else p.pillIdleBg, r)
        tv.setTextColor(if (active) p.pillActiveText else p.textPrimary)
    }

    private fun recolorPanelTexts(view: View, p: DexPalette) {
        if (view is TextView && view !is EditText) {
            view.setTextColor(p.textPrimary)
        } else if (view is ViewGroup) {
            for (i in 0 until view.childCount) {
                recolorPanelTexts(view.getChildAt(i), p)
            }
        }
    }

    private fun showTaskbarPositionMenu(anchor: View) {
        val menu = PopupMenu(this, anchor)
        menu.menu.add("UI Style -> Material You")
        menu.menu.add("UI Style -> Liquid Glass")
        menu.menu.add("Nav Buttons -> Left")
        menu.menu.add("Nav Buttons -> Center")
        menu.menu.add("Nav Buttons -> Right")
        menu.menu.add("App Deck -> Left")
        menu.menu.add("App Deck -> Center")
        menu.menu.add("App Deck -> Right")
        menu.setOnMenuItemClickListener { item ->
            when (item.title.toString()) {
                "UI Style -> Material You" -> setUiTheme(PrefsStore.THEME_MATERIAL_YOU)
                "UI Style -> Liquid Glass" -> setUiTheme(PrefsStore.THEME_LIQUID_GLASS)
                "Nav Buttons -> Left" -> setNavPosition(PrefsStore.POS_LEFT)
                "Nav Buttons -> Center" -> setNavPosition(PrefsStore.POS_CENTER)
                "Nav Buttons -> Right" -> setNavPosition(PrefsStore.POS_RIGHT)
                "App Deck -> Left" -> setDeckPosition(PrefsStore.POS_LEFT)
                "App Deck -> Center" -> setDeckPosition(PrefsStore.POS_CENTER)
                "App Deck -> Right" -> setDeckPosition(PrefsStore.POS_RIGHT)
            }
            true
        }
        try {
            menu.show()
        } catch (_: Throwable) {
            if (!desktopResumed) FreeformLauncher.bringDesktopHome(this, display?.displayId ?: 0)
        }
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

        // Highlight active pills in Quick Settings using current design system palette
        val p = DexThemeStyler.palette(this, prefs.uiTheme, prefs.uiDarkMode)
        styleSegmented(btnNavLeft, navPos == PrefsStore.POS_LEFT, p)
        styleSegmented(btnNavCenter, navPos == PrefsStore.POS_CENTER, p)
        styleSegmented(btnNavRight, navPos == PrefsStore.POS_RIGHT, p)
        styleSegmented(btnDeckLeft, deckPos == PrefsStore.POS_LEFT, p)
        styleSegmented(btnDeckCenter, deckPos == PrefsStore.POS_CENTER, p)
        styleSegmented(btnDeckRight, deckPos == PrefsStore.POS_RIGHT, p)
    }

    private fun refreshAll(forceApps: Boolean = false) {
        if (ioExecutor.isShutdown) return
        ioExecutor.execute {
            val loaded = try {
                AppRepository.loadApps(applicationContext, force = forceApps)
            } catch (_: Throwable) {
                null
            } ?: return@execute
            runOnUiThread {
                if (isFinishing || isDestroyed) return@runOnUiThread
                allApps = loaded
                refreshDesktop()
                filterDrawer(searchApps.text?.toString().orEmpty())
                refreshTaskbar()
                onNotificationsChanged(DexNotificationListener.getNotifications())
            }
        }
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
        if (FreeformLauncher.isRecent(app.packageName)) {
            menu.menu.add("Close App")
        }
        if (FreeformLauncher.recentLaunched().isNotEmpty()) {
            menu.menu.add("Close All Apps")
        }
        menu.setOnMenuItemClickListener { item ->
            when (item.title.toString()) {
                "Open Floating Window" -> launchApp(app, freeform = true)
                "Open Fullscreen" -> launchApp(app, freeform = false)
                "Pin to Taskbar" -> { prefs.pinTaskbar(app.packageName); refreshTaskbar() }
                "Unpin from Taskbar" -> { prefs.unpinTaskbar(app.packageName); refreshTaskbar() }
                "Pin to Desktop" -> { prefs.pinDesktop(app.packageName); refreshDesktop() }
                "Remove from Desktop", "Unpin from Desktop" -> { prefs.unpinDesktop(app.packageName); refreshDesktop() }
                "Close App" -> {
                    FreeformLauncher.removeRecent(app.packageName)
                    DexBridge.closeApp(display?.displayId ?: 0, app.packageName)
                    refreshTaskbar()
                }
                "Close All Apps" -> {
                    FreeformLauncher.clearRecent()
                    DexNavOverlay.hideAllWindowBars()
                    DexBridge.closeAll(display?.displayId ?: 0)
                    refreshTaskbar()
                }
            }
            true
        }
        try {
            menu.show()
        } catch (_: Throwable) {
            if (!desktopResumed) FreeformLauncher.bringDesktopHome(this, display?.displayId ?: 0)
        }
    }

    private fun launchApp(app: AppEntry, freeform: Boolean) {
        closePanels()
        FreeformLauncher.launch(this, app, display?.displayId ?: 0, freeform)
        handler.postDelayed({ refreshTaskbar() }, 350)
        handler.postDelayed({ DexBridge.requestWindowSync() }, 350L)
    }

    private fun launchPackageName(packageName: String, freeform: Boolean) {
        val app = allApps.firstOrNull { it.packageName == packageName }
        if (app != null) {
            launchApp(app, freeform)
        } else {
            FreeformLauncher.launchPackage(this, packageName, null, display?.displayId ?: 0, freeform)
            handler.postDelayed({ refreshTaskbar() }, 350)
            handler.postDelayed({ DexBridge.requestWindowSync() }, 350L)
        }
    }

    private fun launchIntent(intent: Intent, freeform: Boolean) {
        try {
            FreeformLauncher.startOnDisplay(this, intent, display?.displayId ?: 0, freeform)
            handler.postDelayed({ DexBridge.requestWindowSync() }, 350L)
        } catch (_: Throwable) {
            Toast.makeText(this, "Unable to open", Toast.LENGTH_SHORT).show()
        }
    }

    private fun openWifiSettings() {
        val candidates = listOf(
            Intent(Settings.ACTION_WIFI_SETTINGS),
            Intent(Settings.Panel.ACTION_INTERNET_CONNECTIVITY),
            Intent(Settings.ACTION_WIRELESS_SETTINGS)
        )
        for (i in candidates) {
            try {
                if (i.resolveActivity(packageManager) != null) {
                    launchIntent(i, freeform = true)
                    return
                }
            } catch (_: Throwable) {}
        }
        try {
            launchIntent(Intent(Settings.ACTION_WIRELESS_SETTINGS), freeform = true)
        } catch (_: Throwable) {}
    }

    private fun openBluetoothSettings() {
        val candidates = listOf(
            Intent(Settings.ACTION_BLUETOOTH_SETTINGS),
            Intent(Settings.ACTION_WIRELESS_SETTINGS)
        )
        for (i in candidates) {
            try {
                if (i.resolveActivity(packageManager) != null) {
                    launchIntent(i, freeform = true)
                    return
                }
            } catch (_: Throwable) {}
        }
        try {
            launchIntent(Intent(Settings.ACTION_SETTINGS), freeform = true)
        } catch (_: Throwable) {}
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
                if (i.resolveActivity(packageManager) == null) continue
                FreeformLauncher.startOnDisplay(this, i, display?.displayId ?: 0, prefs.defaultFreeform)
                return
            } catch (_: Throwable) {}
        }
        Toast.makeText(this, "No downloads app found", Toast.LENGTH_SHORT).show()
    }

    private fun showRecentsActionsMenu(anchor: View): Boolean {
        if (FreeformLauncher.recentLaunched().isEmpty()) return false
        val menu = PopupMenu(this, anchor)
        menu.menu.add("Close All Apps")
        menu.setOnMenuItemClickListener { item ->
            if (item.title.toString() == "Close All Apps") {
                FreeformLauncher.clearRecent()
                DexNavOverlay.hideAllWindowBars()
                DexBridge.closeAll(display?.displayId ?: 0)
                refreshTaskbar()
            }
            true
        }
        return try {
            menu.show()
            true
        } catch (_: Throwable) {
            false
        }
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
        DexNavOverlay.hideRecentsPopup()
        val wasVisible = panel.visibility == View.VISIBLE && desktopResumed
        if (!desktopResumed) {
            FreeformLauncher.bringDesktopHome(this, display?.displayId ?: 0)
        }
        closePanels()
        if (!wasVisible) {
            panel.visibility = View.VISIBLE
            panelScrim.visibility = View.VISIBLE
            if (panel == appDrawer) {
                searchApps.setText("")
                searchApps.requestFocus()
            } else if (panel == quickPanel) {
                updateWifi()
                DexBridge.requestWifiStatus()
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
            val wm = applicationContext.getSystemService(Context.WIFI_SERVICE) as? WifiManager
            val wifiEnabled = wm?.isWifiEnabled
            val cm = getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
            val network = cm.activeNetwork
            val caps = cm.getNetworkCapabilities(network)
            val connected = caps?.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) == true
            val on = wifiEnabled ?: connected
            wifiIcon.alpha = if (connected) 1.0f else if (on) 0.7f else 0.35f
            updatingWifiSwitch = true
            switchWifi.isChecked = on
            updatingWifiSwitch = false
            if (!on) {
                wifiStatusText.text = "Off"
            } else if (wifiStatusText.text.isNullOrBlank() || wifiStatusText.text == "Checking..." || wifiStatusText.text == "Off") {
                wifiStatusText.text = if (connected) "Connected" else "On"
            }
        } catch (_: Throwable) {
            wifiIcon.alpha = 0.5f
        }
    }

    private fun updateBluetooth() {
        try {
            val bm = applicationContext.getSystemService(Context.BLUETOOTH_SERVICE) as? BluetoothManager
            val adapter = bm?.adapter
            val on = adapter?.isEnabled == true
            bluetoothIcon.alpha = if (on) 0.85f else 0.35f
            updatingBluetoothSwitch = true
            switchBluetooth.isChecked = on
            updatingBluetoothSwitch = false
            if (!on) {
                bluetoothStatusText.text = "Off"
            } else if (bluetoothStatusText.text.isNullOrBlank() ||
                bluetoothStatusText.text == "Checking..." ||
                bluetoothStatusText.text == "Off"
            ) {
                bluetoothStatusText.text = "On"
            }
        } catch (_: Throwable) {
            bluetoothIcon.alpha = 0.5f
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
        private var palette: DexPalette? = null
        fun submit(list: List<AppEntry>) {
            items.clear()
            items.addAll(list)
            notifyDataSetChanged()
        }
        fun updatePalette(p: DexPalette) {
            palette = p
            notifyDataSetChanged()
        }
        override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): DesktopIconVH {
            val v = LayoutInflater.from(parent.context).inflate(R.layout.item_desktop_icon, parent, false)
            return DesktopIconVH(v)
        }
        override fun getItemCount(): Int = items.size
        override fun onBindViewHolder(holder: DesktopIconVH, position: Int) = holder.bind(items[position], palette, onClick, onMenu)
    }

    private class DesktopIconVH(itemView: View) : RecyclerView.ViewHolder(itemView) {
        private val icon: ImageView = itemView.findViewById(R.id.icon)
        private val label: TextView = itemView.findViewById(R.id.label)
        fun bind(app: AppEntry, palette: DexPalette?, onClick: (AppEntry) -> Unit, onMenu: (View, AppEntry) -> Unit) {
            icon.setImageDrawable(app.icon)
            label.text = app.label
            palette?.let {
                label.setTextColor(it.textPrimary)
                label.setShadowLayer(
                    if (it.isDark) 3f else 0f,
                    0f,
                    if (it.isDark) 1f else 0f,
                    if (it.isDark) 0xAA000000.toInt() else 0x00000000
                )
            }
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
        private var palette: DexPalette? = null
        fun submit(list: List<AppEntry>) {
            items.clear()
            items.addAll(list)
            notifyDataSetChanged()
        }
        fun updatePalette(p: DexPalette) {
            palette = p
            notifyDataSetChanged()
        }
        override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): DrawerIconVH {
            val v = LayoutInflater.from(parent.context).inflate(R.layout.item_drawer_icon, parent, false)
            return DrawerIconVH(v)
        }
        override fun getItemCount(): Int = items.size
        override fun onBindViewHolder(holder: DrawerIconVH, position: Int) = holder.bind(items[position], palette, onClick, onMenu)
    }

    private class DrawerIconVH(itemView: View) : RecyclerView.ViewHolder(itemView) {
        private val icon: ImageView = itemView.findViewById(R.id.icon)
        private val label: TextView = itemView.findViewById(R.id.label)
        fun bind(app: AppEntry, palette: DexPalette?, onClick: (AppEntry) -> Unit, onMenu: (View, AppEntry) -> Unit) {
            icon.setImageDrawable(app.icon)
            label.text = app.label
            palette?.let { label.setTextColor(it.textPrimary) }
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
        private var palette: DexPalette? = null
        fun submit(list: List<DexNotif>) {
            items.clear()
            items.addAll(list)
            notifyDataSetChanged()
        }
        fun updatePalette(p: DexPalette) {
            palette = p
            notifyDataSetChanged()
        }
        override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): NotifVH {
            val v = LayoutInflater.from(parent.context).inflate(R.layout.item_notification, parent, false)
            return NotifVH(v)
        }
        override fun getItemCount(): Int = items.size
        override fun onBindViewHolder(holder: NotifVH, position: Int) = holder.bind(items[position], palette, onClick)
    }

    private class NotifVH(itemView: View) : RecyclerView.ViewHolder(itemView) {
        private val app: TextView = itemView.findViewById(R.id.notifApp)
        private val title: TextView = itemView.findViewById(R.id.notifTitle)
        private val text: TextView = itemView.findViewById(R.id.notifText)
        fun bind(n: DexNotif, palette: DexPalette?, onClick: (DexNotif) -> Unit) {
            app.text = n.appName
            title.text = n.title.ifBlank { n.appName }
            title.visibility = if (n.title.isBlank()) View.GONE else View.VISIBLE
            text.text = n.text
            text.visibility = if (n.text.isBlank()) View.GONE else View.VISIBLE
            palette?.let {
                val r = (if (it.isGlass) 14f else 16f) * itemView.resources.displayMetrics.density
                itemView.background = DexThemeStyler.pillDrawable(it.inputBg, r, it.hairline, 1)
                app.setTextColor(it.accent)
                title.setTextColor(it.textPrimary)
                text.setTextColor(it.textSecondary)
            }
            itemView.setOnClickListener { onClick(n) }
        }
    }

    private class GridSpacingDecoration : RecyclerView.ItemDecoration() {
        override fun getItemOffsets(outRect: Rect, view: View, parent: RecyclerView, state: RecyclerView.State) {
            outRect.set(6, 6, 6, 6)
        }
    }

    companion object {
        const val ACTION_SET_THEME = "com.pixeldex.launcher.ACTION_SET_THEME"
    }
}
