package com.tvflash.remote

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.GestureDescription
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.Path
import android.graphics.Point
import android.media.AudioManager
import android.os.Build
import android.os.Bundle
import android.view.Display
import android.view.WindowManager
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo

class ScreenCaptureService : AccessibilityService() {

    override fun onServiceConnected() {
        super.onServiceConnected()
        instance = this
        resumeKeepAlive()
    }

    /** 进程被杀后系统会因无障碍自动重绑本服务——借此顺带拉起 WS 连接，实现自愈。 */
    private fun resumeKeepAlive() {
        val prefs = getSharedPreferences(MainActivity.PREFS, MODE_PRIVATE)
        val url = prefs.getString("url", "").orEmpty()
        val token = prefs.getString("token", "").orEmpty()
        if (url.isEmpty() || token.isEmpty()) return
        val intent = Intent(this, KeepAliveService::class.java)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            startForegroundService(intent)
        } else {
            startService(intent)
        }
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {}

    override fun onInterrupt() {}

    override fun onDestroy() {
        super.onDestroy()
        if (instance === this) {
            instance = null
        }
    }

    fun captureScreen(callback: (Bitmap?) -> Unit) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.R) {
            callback(null)
            return
        }
        takeScreenshot(
            Display.DEFAULT_DISPLAY,
            mainExecutor,
            object : AccessibilityService.TakeScreenshotCallback {
                override fun onSuccess(result: AccessibilityService.ScreenshotResult) {
                    val buffer = result.hardwareBuffer
                    val bitmap = Bitmap.wrapHardwareBuffer(buffer, result.colorSpace)
                        ?.copy(Bitmap.Config.ARGB_8888, false)
                    buffer.close()
                    callback(bitmap)
                }

                override fun onFailure(errorCode: Int) {
                    android.util.Log.e("TvFlash", "takeScreenshot failed: $errorCode")
                    callback(null)
                }
            }
        )
    }

    fun tap(x: Float, y: Float, durationMs: Long = 80L): Boolean {
        val path = Path().apply { moveTo(x, y) }
        val stroke = GestureDescription.StrokeDescription(path, 0L, durationMs)
        val gesture = GestureDescription.Builder().addStroke(stroke).build()
        val ok = dispatchGesture(gesture, object : GestureResultCallback() {
            override fun onCompleted(gestureDescription: GestureDescription?) {
                android.util.Log.d("TvFlash", "gesture completed")
            }

            override fun onCancelled(gestureDescription: GestureDescription?) {
                android.util.Log.e("TvFlash", "gesture CANCELLED")
            }
        }, null)
        android.util.Log.d("TvFlash", "dispatch tap($x,$y,d=$durationMs) queued=$ok")
        return ok
    }

    fun swipe(x1: Float, y1: Float, x2: Float, y2: Float, durationMs: Long): Boolean {
        val path = Path().apply {
            moveTo(x1, y1)
            lineTo(x2, y2)
        }
        val stroke = GestureDescription.StrokeDescription(path, 0L, durationMs)
        return dispatchGesture(GestureDescription.Builder().addStroke(stroke).build(), null, null)
    }

    /** 真实屏幕尺寸（含系统栏）；截图是整屏，注入必须用同一坐标系。 */
    private fun realScreenSize(): Pair<Int, Int> {
        val wm = getSystemService(WindowManager::class.java)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            val b = wm.maximumWindowMetrics.bounds
            return b.width() to b.height()
        }
        val p = Point()
        @Suppress("DEPRECATION")
        wm.defaultDisplay.getRealSize(p)
        return p.x to p.y
    }

    fun tapNormalized(nx: Float, ny: Float, durationMs: Long = 80L): Boolean {
        val (w, h) = realScreenSize()
        val ok = tap(nx * w, ny * h, durationMs)
        android.util.Log.d("TvFlash", "tapNormalized($nx,$ny) screen=${w}x${h} ok=$ok")
        return ok
    }

    fun swipeNormalized(nx1: Float, ny1: Float, nx2: Float, ny2: Float, durationMs: Long): Boolean {
        val (w, h) = realScreenSize()
        return swipe(nx1 * w, ny1 * h, nx2 * w, ny2 * h, durationMs)
    }

    fun systemKey(key: String): Boolean {
        return when (key) {
            "back" -> performGlobalAction(GLOBAL_ACTION_BACK)
            "home" -> performGlobalAction(GLOBAL_ACTION_HOME)
            "vol_up" -> adjustVolume(AudioManager.ADJUST_RAISE)
            "vol_down" -> adjustVolume(AudioManager.ADJUST_LOWER)
            else -> false
        }
    }

    /** 向当前聚焦的输入框写入文字（需先在被控端点亮输入框）。 */
    fun inputText(text: String, enter: Boolean): Boolean {
        val root = rootInActiveWindow ?: run {
            android.util.Log.d("TvFlash", "inputText: no root")
            return false
        }
        val focused = root.findFocus(AccessibilityNodeInfo.FOCUS_INPUT)
        val target = when {
            focused != null && focused.isEditable -> focused
            else -> findFirstEditable(root)
        }
        if (target == null) {
            android.util.Log.d("TvFlash", "inputText: no editable node")
            return false
        }
        target.performAction(AccessibilityNodeInfo.ACTION_FOCUS)
        val args = Bundle().apply {
            putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, text)
        }
        val ok = target.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, args)
        android.util.Log.d(
            "TvFlash",
            "inputText cls=${target.className} focused=${focused != null} editable=${target.isEditable} ok=$ok"
        )
        if (ok && enter) {
            // AccessibilityNodeInfo.ACTION_IME_ENTER (API 30)，部分 SDK 桩未导出该常量
            target.performAction(0x01000000)
        }
        return ok
    }

    private fun findFirstEditable(root: AccessibilityNodeInfo): AccessibilityNodeInfo? {
        val queue = ArrayDeque<AccessibilityNodeInfo>()
        queue.add(root)
        var visited = 0
        while (queue.isNotEmpty() && visited < 300) {
            val node = queue.removeFirst()
            visited++
            if (node.isEditable) return node
            for (i in 0 until node.childCount) {
                node.getChild(i)?.let { queue.add(it) }
            }
        }
        return null
    }

    private fun adjustVolume(direction: Int): Boolean {
        val am = getSystemService(AudioManager::class.java) ?: return false
        am.adjustStreamVolume(AudioManager.STREAM_MUSIC, direction, AudioManager.FLAG_SHOW_UI)
        return true
    }

    companion object {
        @Volatile
        var instance: ScreenCaptureService? = null

        fun isReady(): Boolean = instance != null
    }
}
