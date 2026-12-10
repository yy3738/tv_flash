package com.tvflash.remote

import android.app.Instrumentation

/**
 * 不引入 AndroidX 的测试上下文入口：由 [TvFlashTestRunner] 在 onStart 时注入。
 */
internal object TestInstrumentation {
    @Volatile
    var value: Instrumentation? = null
}
