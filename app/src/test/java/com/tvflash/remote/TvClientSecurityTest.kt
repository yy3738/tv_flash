package com.tvflash.remote

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class TvClientSecurityTest {
    @Test
    fun buildsWssRequestWithoutTokenInUrl() {
        val request = buildTvRequest("https://tv.example.com:16666", "test-device-token")
        // OkHttp HttpUrl 将 ws/wss 规范化成 http/https；newWebSocket 在 https 上仍使用 TLS。
        assertEquals("https://tv.example.com:16666/ws/tv", request.url.toString())
        assertFalse(request.url.toString().contains("token="))
        assertEquals("Bearer test-device-token", request.header("Authorization"))
    }

    @Test
    fun keepsLocalDebugWebsocket() {
        val request = buildTvRequest("http://127.0.0.1:8080", "local-token")
        assertEquals("http://127.0.0.1:8080/ws/tv", request.url.toString())
    }

    @Test
    fun stopsReconnectingAfterAuthenticationFailure() {
        assertFalse(shouldReconnectAfterFailure(401))
        assertFalse(shouldReconnectAfterFailure(403))
        assertFalse(shouldReconnectAfterFailure(4401))
        assertFalse(shouldReconnectAfterFailure(4403))
        assertTrue(shouldReconnectAfterFailure(500))
        assertTrue(shouldReconnectAfterFailure(1006))
        assertTrue(shouldReconnectAfterFailure(null))
    }
}
