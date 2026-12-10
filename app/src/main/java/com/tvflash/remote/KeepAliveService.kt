package com.tvflash.remote

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Intent
import android.os.Build
import android.os.IBinder

class KeepAliveService : Service() {

    private var client: TvClient? = null

    private val stateListener: (String) -> Unit = { updateNotification() }

    override fun onCreate() {
        super.onCreate()
        ConnectionState.addListener(stateListener)
        startForeground(NOTIF_ID, buildNotification())
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_DISCONNECT) {
            getSharedPreferences(MainActivity.PREFS, MODE_PRIVATE)
                .edit().putBoolean(PAUSED_KEY, true).apply()
            client?.disconnectPermanently()
            updateNotification()
            stopSelf()
            return START_NOT_STICKY
        }
        connectFromPrefs()
        return START_STICKY
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onDestroy() {
        ConnectionState.removeListener(stateListener)
        client?.close()
        super.onDestroy()
    }

    private fun connectFromPrefs() {
        val prefs = getSharedPreferences(MainActivity.PREFS, MODE_PRIVATE)
        if (prefs.getBoolean(PAUSED_KEY, false)) {
            client?.close()
            client = null
            ConnectionState.text = "已断开协助"
            stopSelf()
            return
        }
        val url = prefs.getString("url", "").orEmpty()
        val token = try {
            CredentialStore(this).readToken()
        } catch (e: CredentialStoreException) {
            client?.close()
            client = null
            ConnectionState.text = e.message ?: "令牌需要重新配置"
            android.util.Log.e("TvFlash", "Unable to decrypt device token", e)
            return
        }
        if (url.isEmpty() || token.isEmpty()) {
            client?.close()
            client = null
            ConnectionState.text = "未配置 NAS 地址或令牌"
            return
        }
        client?.close()
        client = TvClient(url, token) { state -> ConnectionState.text = state }
        client?.connect()
    }

    private fun updateNotification() {
        val nm = getSystemService(NotificationManager::class.java)
        nm.notify(NOTIF_ID, buildNotification())
    }

    private fun buildNotification(): Notification {
        val builder = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val nm = getSystemService(NotificationManager::class.java)
            if (nm.getNotificationChannel(CHANNEL_ID) == null) {
                nm.createNotificationChannel(
                    NotificationChannel(CHANNEL_ID, "TV Flash", NotificationManager.IMPORTANCE_LOW)
                )
            }
            Notification.Builder(this, CHANNEL_ID)
        } else {
            @Suppress("DEPRECATION")
            Notification.Builder(this)
        }

        val disconnect = Intent(this, KeepAliveService::class.java).setAction(ACTION_DISCONNECT)
        val flags = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        } else {
            PendingIntent.FLAG_UPDATE_CURRENT
        }
        val pi = PendingIntent.getService(this, 0, disconnect, flags)

        return builder
            .setContentTitle("TV Flash")
            .setContentText("状态：" + ConnectionState.text)
            .setSmallIcon(android.R.drawable.stat_notify_sync)
            .setOngoing(true)
            .addAction(android.R.drawable.ic_menu_close_clear_cancel, "断开协助", pi)
            .build()
    }

    companion object {
        const val ACTION_RECONNECT = "com.tvflash.remote.RECONNECT"
        const val ACTION_DISCONNECT = "com.tvflash.remote.DISCONNECT"
        const val PAUSED_KEY = "connection_paused"
        private const val CHANNEL_ID = "tvflash_keepalive"
        private const val NOTIF_ID = 1001
    }
}
