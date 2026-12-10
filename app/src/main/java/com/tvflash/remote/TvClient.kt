package com.tvflash.remote

import android.graphics.Bitmap
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okio.ByteString
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.util.concurrent.TimeUnit

internal fun buildTvRequest(baseUrl: String, token: String): Request {
    val parsed = baseUrl.trim().toHttpUrlOrNull()
        ?: throw IllegalArgumentException("NAS 地址无效")
    require(parsed.scheme == "http" || parsed.scheme == "https") { "仅支持 http/https" }
    require(parsed.username.isEmpty() && parsed.password.isEmpty()) { "地址不能包含账号密码" }
    val wsUrl = parsed.newBuilder()
        .encodedPath("/ws/tv")
        .query(null)
        .fragment(null)
        .build()
    return Request.Builder()
        .url(wsUrl)
        .header("Authorization", "Bearer $token")
        .build()
}

internal fun shouldReconnectAfterFailure(code: Int?): Boolean =
    code != 401 && code != 403 && code != 4401 && code != 4403

/** 电视端连接 NAS 的 WebSocket 客户端：接收指令、回传快照，断线自动重连。 */
class TvClient(
    private val baseUrl: String,
    private val token: String,
    private val onState: (String) -> Unit,
) {
    private val http = OkHttpClient.Builder()
        .pingInterval(30, TimeUnit.SECONDS)
        .build()
    private val handler = Handler(Looper.getMainLooper())
    @Volatile
    private var ws: WebSocket? = null
    @Volatile
    private var manualClose = false
    @Volatile
    private var stopReconnect = false
    private var lastSnapshotAt = 0L
    private var snapshotPending = false

    private val reconnect = Runnable { connectInternal() }

    fun connect() {
        manualClose = false
        stopReconnect = false
        handler.removeCallbacks(reconnect)
        connectInternal()
    }

    private fun connectInternal() {
        if (manualClose || stopReconnect) return
        if (BuildConfig.IS_RELEASE && !baseUrl.trim().startsWith("https://", ignoreCase = true)) {
            stopReconnect = true
            onState("正式版仅支持 https:// 地址")
            return
        }
        val request = try {
            buildTvRequest(baseUrl, token)
        } catch (e: IllegalArgumentException) {
            stopReconnect = true
            onState("NAS 地址无效，请检查配置")
            return
        }
        ws = http.newWebSocket(request, object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                onState("已连接 NAS")
            }

            override fun onMessage(webSocket: WebSocket, text: String) {
                handleCommand(text)
            }

            override fun onMessage(webSocket: WebSocket, bytes: ByteString) {
                // 电视端不接收二进制
            }

            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                if (manualClose) return
                if (!shouldReconnectAfterFailure(response?.code)) {
                    stopReconnect = true
                    onState("令牌失效，请重新配置")
                    return
                }
                onState("断开，${RECONNECT_DELAY_MS / 1000}s 后重连")
                scheduleReconnect()
            }

            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
                if (manualClose) {
                    onState("已断开协助")
                    return
                }
                if (!shouldReconnectAfterFailure(code)) {
                    stopReconnect = true
                    onState("令牌失效，请重新配置")
                    return
                }
                onState("已断开，${RECONNECT_DELAY_MS / 1000}s 后重连")
                scheduleReconnect()
            }
        })
    }

    private fun scheduleReconnect() {
        if (manualClose || stopReconnect) return
        handler.removeCallbacks(reconnect)
        handler.postDelayed(reconnect, RECONNECT_DELAY_MS)
    }

    /** 交互执行后主动推一帧（等 UI 稳定），页面无需等下一次轮询。 */
    private fun scheduleActionSnapshot() {
        handler.postDelayed({ sendSnapshot() }, ACTION_SNAPSHOT_DELAY_MS)
    }

    private fun handleCommand(text: String) {
        val obj = try {
            JSONObject(text)
        } catch (e: Exception) {
            return
        }
        android.util.Log.d("TvFlash", "cmd type=${obj.optString("type")}")
        when (obj.optString("type")) {
            "snapshot_request" -> sendSnapshot()
            "tap" -> {
                val x = obj.optDouble("x", Double.NaN)
                val y = obj.optDouble("y", Double.NaN)
                val d = obj.optLong("durationMs", 80L)
                if (!validCoordinate(x) || !validCoordinate(y) || d !in 30L..2000L) return
                val ok = ScreenCaptureService.instance?.tapNormalized(x.toFloat(), y.toFloat(), d)
                android.util.Log.d("TvFlash", "tap completed=$ok")
                scheduleActionSnapshot()
            }
            "swipe" -> {
                val x1 = obj.optDouble("x1", Double.NaN)
                val y1 = obj.optDouble("y1", Double.NaN)
                val x2 = obj.optDouble("x2", Double.NaN)
                val y2 = obj.optDouble("y2", Double.NaN)
                val d = obj.optLong("durationMs", 200L)
                if (listOf(x1, y1, x2, y2).any { !validCoordinate(it) } || d !in 30L..2000L) return
                ScreenCaptureService.instance?.swipeNormalized(
                    x1.toFloat(), y1.toFloat(), x2.toFloat(), y2.toFloat(), d,
                )
                scheduleActionSnapshot()
            }
            "system_key" -> {
                val key = obj.optString("key")
                if (key !in ALLOWED_SYSTEM_KEYS) return
                ScreenCaptureService.instance?.systemKey(key)
                scheduleActionSnapshot()
            }
            "text" -> {
                val v = obj.optString("value", "")
                val enter = obj.optBoolean("enter", false)
                if (v.length > MAX_TEXT_LENGTH) return
                val ok = ScreenCaptureService.instance?.inputText(v, enter)
                android.util.Log.d("TvFlash", "inputText len=${v.length} enter=$enter ok=$ok")
                scheduleActionSnapshot()
            }
            else -> Unit
        }
    }

    private fun validCoordinate(value: Double): Boolean = value.isFinite() && value in 0.0..1.0

    /** 系统对无障碍截图有约 1s 的最小间隔（过密会返回错误码 3）。
     *  不足间隔的请求不丢弃，排队延迟执行，把节奏钳制在系统允许的上限。 */
    private fun sendSnapshot() {
        val now = SystemClock.elapsedRealtime()
        val wait = SNAPSHOT_MIN_INTERVAL_MS - (now - lastSnapshotAt)
        if (wait <= 0L) {
            doSnapshot()
        } else if (!snapshotPending) {
            snapshotPending = true
            handler.postDelayed({
                snapshotPending = false
                doSnapshot()
            }, wait)
        }
    }

    private fun doSnapshot() {
        lastSnapshotAt = SystemClock.elapsedRealtime()
        val service = ScreenCaptureService.instance ?: return
        service.captureScreen { bmp ->
            if (bmp == null) return@captureScreen
            val scaled = if (bmp.width > MAX_IMAGE_WIDTH) {
                val h = bmp.height * MAX_IMAGE_WIDTH / bmp.width
                Bitmap.createScaledBitmap(bmp, MAX_IMAGE_WIDTH, h, true)
            } else {
                bmp
            }
            val format = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                Bitmap.CompressFormat.WEBP_LOSSY
            } else {
                @Suppress("DEPRECATION")
                Bitmap.CompressFormat.WEBP
            }
            val out = ByteArrayOutputStream()
            scaled.compress(format, IMAGE_QUALITY, out)
            if (scaled !== bmp) scaled.recycle()
            val data = out.toByteArray()
            // 帧头：[0x01=快照][0x02=WebP][data]
            val payload = ByteArray(data.size + 2)
            payload[0] = 0x01
            payload[1] = 0x02
            System.arraycopy(data, 0, payload, 2, data.size)
            ws?.send(ByteString.of(*payload))
        }
    }

    fun close() {
        manualClose = true
        handler.removeCallbacks(reconnect)
        try {
            ws?.close(1000, null)
        } catch (e: Exception) {
            // ignore
        }
        ws = null
    }

    /** 用户主动断开：关闭连接并停止自动重连；恢复需由 App 重新发起连接。 */
    fun disconnectPermanently() {
        close()
        onState("已断开协助")
    }

    companion object {
        private const val RECONNECT_DELAY_MS = 3000L
        private const val SNAPSHOT_MIN_INTERVAL_MS = 1000L
        private const val ACTION_SNAPSHOT_DELAY_MS = 350L
        private const val MAX_IMAGE_WIDTH = 1280
        private const val IMAGE_QUALITY = 70
        private const val MAX_TEXT_LENGTH = 512
        private val ALLOWED_SYSTEM_KEYS = setOf("back", "home", "vol_up", "vol_down")
    }
}
