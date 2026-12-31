package com.pixeldex.launcher

import android.graphics.Rect
import android.util.Log
import java.util.concurrent.atomic.AtomicInteger

/**
 * Sends structured control commands to the PC ADB bridge via logcat.
 * Format: CMD|<bootTag>|<seq>|<ACTION>|<arg1>|<arg2>
 */
object DexBridge {

    private const val TAG = "PixelDeXCmd"
    private val bootTag = System.currentTimeMillis().toString()
    private val seq = AtomicInteger(0)

    const val ACTION_WIFI_STATE = "com.pixeldex.launcher.ACTION_WIFI_STATE"
    const val ACTION_BLUETOOTH_STATE = "com.pixeldex.launcher.ACTION_BLUETOOTH_STATE"
    const val ACTION_TASKS_UPDATED = "com.pixeldex.launcher.ACTION_TASKS_UPDATED"
    const val ACTION_WINDOWS_SYNC = "com.pixeldex.launcher.ACTION_WINDOWS_SYNC"
    const val ACTION_IME_MODE_CHANGED = "com.pixeldex.launcher.ACTION_IME_MODE_CHANGED"

    private fun send(action: String, arg1: String = "", arg2: String = "") {
        Log.i(TAG, "CMD|$bootTag|${seq.incrementAndGet()}|$action|$arg1|$arg2")
    }

    fun closeApp(displayId: Int, packageName: String) {
        send("CLOSE_APP", displayId.toString(), packageName)
    }

    fun closeAll(displayId: Int) {
        send("CLOSE_ALL", displayId.toString(), "")
    }

    fun resizeTask(displayId: Int, packageName: String, bounds: Rect) {
        send(
            "RESIZE_TASK",
            displayId.toString(),
            "$packageName:${bounds.left},${bounds.top},${bounds.right},${bounds.bottom}"
        )
    }

    fun maximizeDesktop(displayId: Int) {
        send("MAXIMIZE_DESKTOP", displayId.toString(), "")
    }

    fun toggleWifi(enable: Boolean, force: Boolean = false) {
        send("WIFI_TOGGLE", if (enable) "enable" else "disable", if (force) "1" else "0")
    }

    fun requestWifiStatus() {
        send("WIFI_STATUS", "", "")
    }

    fun toggleBluetooth(enable: Boolean) {
        send("BLUETOOTH_TOGGLE", if (enable) "enable" else "disable", "")
    }

    fun requestBluetoothStatus() {
        send("BLUETOOTH_STATUS", "", "")
    }

    fun requestWindowSync() {
        send("SYNC_WINDOWS", "", "")
    }
}
