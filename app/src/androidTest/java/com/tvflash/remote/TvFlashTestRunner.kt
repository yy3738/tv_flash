package com.tvflash.remote

import android.app.Activity
import android.app.Instrumentation
import android.os.Bundle
import org.junit.runner.Description
import org.junit.runner.JUnitCore
import org.junit.runner.notification.Failure
import org.junit.runner.notification.RunListener

/**
 * 不引入 AndroidX 的最小 Instrumentation runner：用 JUnit4 的 JUnitCore 跑 androidTest，
 * 并按 `am instrument` 的协议输出状态，供 adb / Gradle 读取。
 */
class TvFlashTestRunner : Instrumentation() {

    override fun onCreate(arguments: Bundle?) {
        super.onCreate(arguments)
        start()
    }

    override fun onStart() {
        super.onStart()
        TestInstrumentation.value = this
        Thread(::runAllTests, "tvflash-instrumentation").start()
    }

    private fun runAllTests() {
        val result = Bundle()
        val outcome = try {
            JUnitCore()
                .apply { addListener(StatusListener()) }
                .run(CredentialStoreInstrumentedTest::class.java)
        } catch (t: Throwable) {
            result.putString(REPORT_KEY_STREAMRESULT, "测试运行失败: ${t.stackTraceToString()}")
            finish(Activity.RESULT_CANCELED, result)
            return
        }

        val summary = buildString {
            append(if (outcome.wasSuccessful()) "OK" else "FAILURES!!!")
            append(" (${outcome.runCount} tests, ${outcome.failureCount} failures, ")
            append("${outcome.ignoreCount} ignored)")
            outcome.failures.forEach { append("\n\n").append(it.toString()) }
        }
        result.putString(REPORT_KEY_STREAMRESULT, summary)
        finish(
            if (outcome.wasSuccessful()) Activity.RESULT_OK else Activity.RESULT_CANCELED,
            result,
        )
    }

    private inner class StatusListener : RunListener() {
        private var failed = false

        override fun testStarted(description: Description) {
            failed = false
            sendStatus(STATUS_CODE_START, description.toBundle())
        }

        override fun testFailure(failure: Failure) {
            failed = true
            sendStatus(STATUS_CODE_FAILURE, failure.description.toBundle().apply {
                putString("stack", failure.trace)
            })
        }

        override fun testFinished(description: Description) {
            if (!failed) sendStatus(STATUS_CODE_OK, description.toBundle())
        }

        override fun testIgnored(description: Description) {
            sendStatus(STATUS_CODE_IGNORED, description.toBundle())
        }
    }

    private fun Description.toBundle() = Bundle().apply {
        putString("class", className)
        putString("test", methodName)
    }

    private companion object {
        const val STATUS_CODE_START = 1
        const val STATUS_CODE_OK = 0
        const val STATUS_CODE_IGNORED = -3
        const val STATUS_CODE_FAILURE = -2
    }
}
