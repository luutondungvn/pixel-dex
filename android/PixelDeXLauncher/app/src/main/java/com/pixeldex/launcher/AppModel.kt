package com.pixeldex.launcher

import android.content.Context
import android.content.Intent
import android.content.SharedPreferences
import android.content.pm.PackageManager
import android.graphics.drawable.Drawable

/** A single launchable application shown on the DeX desktop / drawer / taskbar. */
data class AppEntry(
    val packageName: String,
    val activityName: String,
    val label: String,
    val icon: Drawable
)

/** Queries and caches every launchable app (ACTION_MAIN + CATEGORY_LAUNCHER). */
object AppRepository {

    const val SELF_PACKAGE = "com.pixeldex.launcher"

    @Volatile
    private var cache: List<AppEntry>? = null

    fun apps(context: Context, forceRefresh: Boolean = false): List<AppEntry> {
        if (!forceRefresh) cache?.let { return it }

        val pm = context.packageManager
        val intent = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER)
        val resolved = pm.queryIntentActivities(intent, PackageManager.MATCH_ALL)

        val seen = HashSet<String>()
        val list = ArrayList<AppEntry>(resolved.size)
        for (info in resolved) {
            val pkg = info.activityInfo?.packageName ?: continue
            if (pkg == SELF_PACKAGE) continue
            val key = "$pkg/${info.activityInfo.name}"
            if (!seen.add(key)) continue
            list.add(
                AppEntry(
                    packageName = pkg,
                    activityName = info.activityInfo.name,
                    label = info.loadLabel(pm)?.toString() ?: pkg,
                    icon = info.loadIcon(pm)
                )
            )
        }
        list.sortWith(compareBy { it.label.lowercase() })
        cache = list
        return list
    }

    fun byPackage(context: Context, packageName: String): AppEntry? =
        apps(context).firstOrNull { it.packageName == packageName }

    fun loadApps(context: Context, force: Boolean = false): List<AppEntry> =
        apps(context, forceRefresh = force)

    fun findByPackage(context: Context, packageName: String): AppEntry? =
        byPackage(context, packageName)

    fun invalidate() {
        cache = null
    }
}

/**
 * SharedPreferences-backed desktop/taskbar pinning plus launch-mode preference.
 * On first launch the pins are auto-seeded with up to 8 (desktop) / 5 (taskbar)
 * installed common apps.
 */
class PrefsStore(context: Context) {

    private val appContext = context.applicationContext
    private val prefs: SharedPreferences =
        appContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    /** Ordered package names pinned to the desktop grid. */
    var desktopPinned: MutableList<String>
        get() = readList(KEY_DESKTOP, seedCount = 8)
        set(value) = writeList(KEY_DESKTOP, value)

    /** Ordered package names pinned to the bottom taskbar. */
    var taskbarPinned: MutableList<String>
        get() = readList(KEY_TASKBAR, seedCount = 5)
        set(value) = writeList(KEY_TASKBAR, value)

    /** true -> single click opens a floating (freeform) window, false -> fullscreen. */
    var defaultFreeform: Boolean
        get() = prefs.getBoolean(KEY_FREEFORM, true)
        set(value) {
            prefs.edit().putBoolean(KEY_FREEFORM, value).apply()
        }

    var navPosition: String
        get() = prefs.getString(KEY_NAV_POS, POS_LEFT) ?: POS_LEFT
        set(value) = prefs.edit().putString(KEY_NAV_POS, normalizePos(value)).apply()

    var deckPosition: String
        get() = prefs.getString(KEY_DECK_POS, POS_CENTER) ?: POS_CENTER
        set(value) = prefs.edit().putString(KEY_DECK_POS, normalizePos(value)).apply()

    var uiTheme: String
        get() = prefs.getString(KEY_UI_THEME, THEME_MATERIAL_YOU) ?: THEME_MATERIAL_YOU
        set(value) = prefs.edit().putString(KEY_UI_THEME, normalizeTheme(value)).apply()

    var uiDarkMode: Boolean
        get() = prefs.getBoolean(KEY_UI_DARK, true)
        set(value) = prefs.edit().putBoolean(KEY_UI_DARK, value).apply()

    var imeMode: String
        get() = if (prefs.getString(KEY_IME_MODE, IME_EN)?.lowercase() == IME_VI) IME_VI else IME_EN
        set(value) = prefs.edit().putString(KEY_IME_MODE, if (value.lowercase() == IME_VI) IME_VI else IME_EN).apply()

    private fun normalizeTheme(value: String): String = when (value.lowercase()) {
        THEME_LIQUID_GLASS, "liquid-glass" -> THEME_LIQUID_GLASS
        else -> THEME_MATERIAL_YOU
    }

    private fun normalizePos(value: String): String = when (value.lowercase()) {
        POS_LEFT -> POS_LEFT
        POS_CENTER -> POS_CENTER
        POS_RIGHT -> POS_RIGHT
        else -> POS_LEFT
    }

    fun ensureDefaults(context: Context) {
        // Trigger first-launch seeding if not seeded yet.
        desktopPinned
        taskbarPinned
    }

    fun pinDesktop(packageName: String) = toggleDesktop(packageName, true)
    fun unpinDesktop(packageName: String) = toggleDesktop(packageName, false)

    fun toggleDesktop(packageName: String, pin: Boolean? = null) {
        val list = desktopPinned
        val wantPin = pin ?: !list.contains(packageName)
        if (wantPin && !list.contains(packageName)) list.add(packageName)
        if (!wantPin) list.remove(packageName)
        desktopPinned = list
    }

    fun pinTaskbar(packageName: String) = toggleTaskbar(packageName, true)
    fun unpinTaskbar(packageName: String) = toggleTaskbar(packageName, false)

    fun toggleTaskbar(packageName: String, pin: Boolean? = null) {
        val list = taskbarPinned
        val wantPin = pin ?: !list.contains(packageName)
        if (wantPin && !list.contains(packageName)) list.add(packageName)
        if (!wantPin) list.remove(packageName)
        taskbarPinned = list
    }

    // ---------------------------------------------------------------- seeding

    private fun readList(key: String, seedCount: Int): MutableList<String> {
        val raw = prefs.getString(key, null)
        if (raw != null) return raw.split(SEPARATOR).filter { it.isNotEmpty() }.toMutableList()

        // First launch: seed up to `seedCount` installed common apps.
        val seeded = seedCommonApps(seedCount)
        if (seeded.isNotEmpty()) writeList(key, seeded)
        return seeded.toMutableList()
    }

    private fun writeList(key: String, value: List<String>) {
        prefs.edit().putString(key, value.joinToString(SEPARATOR)).apply()
    }

    private fun seedCommonApps(limit: Int): List<String> {
        val installed = AppRepository.apps(appContext)
        if (installed.isEmpty()) return emptyList()

        val byPackage = HashMap<String, AppEntry>(installed.size)
        val byLabel = HashMap<String, AppEntry>(installed.size)
        for (entry in installed) {
            byPackage[entry.packageName] = entry
            byLabel[entry.label.lowercase()] = entry
        }

        val seeded = LinkedHashSet<String>()
        for (pkg in COMMON_PACKAGES) {
            if (seeded.size >= limit) break
            if (byPackage.containsKey(pkg)) seeded.add(pkg)
        }
        // Label fallback covers OEM package-name differences (Files, Gallery...).
        for (label in COMMON_LABELS) {
            if (seeded.size >= limit) break
            val entry = byLabel[label.lowercase()] ?: continue
            seeded.add(entry.packageName)
        }
        return seeded.toList()
    }

    companion object {
        const val POS_LEFT = "left"
        const val POS_CENTER = "center"
        const val POS_RIGHT = "right"
        const val THEME_MATERIAL_YOU = "material_you"
        const val THEME_LIQUID_GLASS = "liquid_glass"
        const val IME_EN = "en"
        const val IME_VI = "vi"
        private const val PREFS = "pixeldex_prefs"
        private const val KEY_DESKTOP = "desktop_pinned"
        private const val KEY_TASKBAR = "taskbar_pinned"
        private const val KEY_FREEFORM = "default_freeform"
        private const val KEY_NAV_POS = "nav_position"
        private const val KEY_DECK_POS = "deck_position"
        private const val KEY_UI_THEME = "ui_theme"
        private const val KEY_UI_DARK = "ui_dark_mode"
        private const val KEY_IME_MODE = "ime_mode"
        private const val SEPARATOR = "|"

        /** Common apps seeded onto the desktop (up to 8) and taskbar (up to 5). */
        private val COMMON_PACKAGES = listOf(
            "com.android.settings",                  // Settings
            "com.android.chrome",                    // Chrome
            "com.google.android.apps.nbu.files",     // Files
            "com.google.android.documentsui",         // Files (AOSP)
            "com.google.android.youtube",            // YouTube
            "com.google.android.apps.photos",        // Photos
            "com.google.android.calculator",         // Calculator
            "com.android.vending",                   // Play Store
            "com.sec.android.gallery3d",             // Gallery
            "com.google.android.apps.messaging",     // Messages
            "com.google.android.calendar"            // Calendar
        )

        private val COMMON_LABELS = listOf(
            "Settings",
            "Chrome",
            "Files",
            "YouTube",
            "Photos",
            "Calculator",
            "Play Store",
            "Gallery",
            "Messages",
            "Calendar"
        )
    }
}
