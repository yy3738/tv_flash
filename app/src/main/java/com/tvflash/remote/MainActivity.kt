package com.tvflash.remote

import android.app.Activity
import android.content.Intent
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.text.InputType
import android.widget.Button
import android.widget.EditText
import android.widget.ImageView
import android.widget.TextView

class MainActivity : Activity() {

    private lateinit var credentials: CredentialStore
    private lateinit var tvStatus: TextView
    private lateinit var etUrl: EditText
    private lateinit var etToken: EditText
    private lateinit var ivPreview: ImageView
    private val handler = Handler(Looper.getMainLooper())
    private val ticker = object : Runnable {
        override fun run() {
            refreshStatus()
            handler.postDelayed(this, 1000)
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)

        credentials = CredentialStore(this)
        tvStatus = findViewById(R.id.tvStatus)
        etUrl = findViewById(R.id.etUrl)
        etToken = findViewById(R.id.etToken)
        ivPreview = findViewById(R.id.ivPreview)

        val prefs = getSharedPreferences(PREFS, MODE_PRIVATE)
        etUrl.setText(prefs.getString("url", "http://127.0.0.1:8080"))
        etToken.inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD
        updateTokenHint()

        findViewById<Button>(R.id.btnSave).setOnClickListener { saveConfiguration() }

        findViewById<Button>(R.id.btnSnap).setOnClickListener { localSnapshot() }

        // 已配置过则自动拉起常驻连接（打开 App 即恢复，无需手动点保存）
        if (prefs.getString("url", "").orEmpty().isNotEmpty() && credentials.hasToken()) {
            startKeepAlive()
        }
    }

    override fun onResume() {
        super.onResume()
        handler.post(ticker)
    }

    override fun onPause() {
        super.onPause()
        handler.removeCallbacks(ticker)
    }

    private fun refreshStatus() {
        val acc = if (ScreenCaptureService.isReady()) "已开启" else "未开启"
        tvStatus.text = "无障碍:$acc | " + ConnectionState.text
    }

    private fun saveConfiguration() {
        val url = etUrl.text.toString().trim()
        val inputToken = etToken.text.toString().trim()
        if (!url.startsWith("http://") && !url.startsWith("https://")) {
            etUrl.error = "请输入以 http:// 或 https:// 开头的 NAS 地址"
            return
        }
        try {
            if (inputToken.isNotEmpty()) {
                credentials.saveToken(inputToken)
            } else if (!credentials.hasToken()) {
                etToken.error = "请输入设备令牌"
                return
            }
        } catch (e: CredentialStoreException) {
            ConnectionState.text = e.message ?: "令牌保存失败"
            return
        }
        getSharedPreferences(PREFS, MODE_PRIVATE).edit().putString("url", url).apply()
        etToken.text.clear()
        updateTokenHint()
        ConnectionState.text = "保存，正在连接…"
        startKeepAlive()
    }

    private fun updateTokenHint() {
        etToken.hint = if (credentials.hasToken()) "令牌已保存（留空保持不变）" else "设备令牌"
    }

    private fun startKeepAlive() {
        getSharedPreferences(PREFS, MODE_PRIVATE)
            .edit().putBoolean(KeepAliveService.PAUSED_KEY, false).apply()
        val intent = Intent(this, KeepAliveService::class.java)
            .setAction(KeepAliveService.ACTION_RECONNECT)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            startForegroundService(intent)
        } else {
            startService(intent)
        }
    }

    private fun localSnapshot() {
        if (!ScreenCaptureService.isReady()) {
            tvStatus.text = "无障碍未开启"
            return
        }
        ScreenCaptureService.instance?.captureScreen { bmp ->
            runOnUiThread {
                if (bmp != null) {
                    ivPreview.setImageBitmap(bmp)
                    tvStatus.text = "截图 ${bmp.width}x${bmp.height}"
                } else {
                    tvStatus.text = "截图失败"
                }
            }
        }
    }

    companion object {
        const val PREFS = "tvflash"
    }
}
