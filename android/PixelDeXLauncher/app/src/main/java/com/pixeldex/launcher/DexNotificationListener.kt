package com.pixeldex.launcher

import android.service.notification.NotificationListenerService
import android.service.notification.StatusBarNotification

data class DexNotif(
    val key: String,
    val packageName: String,
    val appName: String,
    val title: String,
    val text: String,
    val postTime: Long
)

class DexNotificationListener : NotificationListenerService() {

    interface Listener {
        fun onNotificationsChanged(items: List<DexNotif>)
    }

    companion object {
        private val listeners = mutableSetOf<Listener>()
        private val items = linkedMapOf<String, DexNotif>()
        @Volatile
        private var instance: DexNotificationListener? = null

        fun register(listener: Listener) {
            synchronized(this) {
                listeners.add(listener)
                listener.onNotificationsChanged(items.values.sortedByDescending { it.postTime })
            }
        }

        fun unregister(listener: Listener) {
            synchronized(this) { listeners.remove(listener) }
        }

        fun getNotifications(): List<DexNotif> = synchronized(this) {
            items.values.sortedByDescending { it.postTime }
        }

        fun clearAll() {
            try {
                instance?.cancelAllNotifications()
            } catch (_: Throwable) {
            }
            synchronized(this) {
                items.clear()
                notifyListenersLocked()
            }
        }

        private fun notifyListenersLocked() {
            val snapshot = items.values.sortedByDescending { it.postTime }
            listeners.toList().forEach { it.onNotificationsChanged(snapshot) }
        }
    }

    override fun onListenerConnected() {
        super.onListenerConnected()
        instance = this
        refresh()
    }

    override fun onListenerDisconnected() {
        super.onListenerDisconnected()
        if (instance == this) instance = null
    }

    override fun onNotificationPosted(sbn: StatusBarNotification?) {
        if (sbn == null) return
        val notif = toDexNotif(sbn) ?: return
        synchronized(Companion) {
            items[notif.key] = notif
            notifyListenersLocked()
        }
    }

    override fun onNotificationRemoved(sbn: StatusBarNotification?) {
        if (sbn == null) return
        synchronized(Companion) {
            items.remove(sbn.key)
            notifyListenersLocked()
        }
    }

    private fun refresh() {
        val active = try { activeNotifications?.toList().orEmpty() } catch (_: Throwable) { emptyList() }
        synchronized(Companion) {
            items.clear()
            active.mapNotNull { toDexNotif(it) }.forEach { items[it.key] = it }
            notifyListenersLocked()
        }
    }

    private fun toDexNotif(sbn: StatusBarNotification): DexNotif? {
        if (sbn.packageName == packageName) return null
        val extras = sbn.notification.extras
        val title = extras?.getCharSequence("android.title")?.toString()?.trim().orEmpty()
        val text = (extras?.getCharSequence("android.text")
            ?: extras?.getCharSequence("android.bigText"))?.toString()?.trim().orEmpty()
        if (title.isBlank() && text.isBlank()) return null
        val appName = try {
            val pm = applicationContext.packageManager
            val ai = pm.getApplicationInfo(sbn.packageName, 0)
            pm.getApplicationLabel(ai).toString()
        } catch (_: Throwable) {
            sbn.packageName
        }
        return DexNotif(
            key = sbn.key ?: "${sbn.packageName}_${sbn.postTime}",
            packageName = sbn.packageName,
            appName = appName,
            title = title,
            text = text,
            postTime = sbn.postTime
        )
    }
}
