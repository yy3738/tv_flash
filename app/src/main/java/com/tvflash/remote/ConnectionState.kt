package com.tvflash.remote

import java.util.concurrent.CopyOnWriteArrayList

object ConnectionState {
    private val listeners = CopyOnWriteArrayList<(String) -> Unit>()

    @Volatile
    var text: String = "未连接"
        set(value) {
            field = value
            listeners.forEach { it(value) }
        }

    fun addListener(l: (String) -> Unit) {
        listeners.add(l)
    }

    fun removeListener(l: (String) -> Unit) {
        listeners.remove(l)
    }
}
