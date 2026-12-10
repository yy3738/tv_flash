package com.tvflash.remote

import android.app.Instrumentation
import android.content.Context
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNotEquals
import org.junit.Assert.fail
import org.junit.Before
import org.junit.Test

class CredentialStoreInstrumentedTest {
    private lateinit var store: CredentialStore

    private val instrumentation: Instrumentation
        get() = requireNotNull(TestInstrumentation.value) {
            "必须通过 TvFlashTestRunner 运行"
        }

    @Before
    fun setUp() {
        store = CredentialStore(instrumentation.targetContext)
        instrumentation.targetContext
            .getSharedPreferences(MainActivity.PREFS, Context.MODE_PRIVATE)
            .edit().clear().commit()
    }

    @Test
    fun testLegacyTokenMigratesOnceAndNeverReturnsToPlaintext() {
        val prefs = instrumentation.targetContext.getSharedPreferences(MainActivity.PREFS, Context.MODE_PRIVATE)
        prefs.edit().putString("token", "test-migration-secret").commit()
        assertEquals("test-migration-secret", store.readToken())
        assertFalse(prefs.contains("token"))
        val encrypted = prefs.getString(CredentialStore.ENCRYPTED_TOKEN, null)
        assertNotNull(encrypted)
        assertNotEquals("test-migration-secret", encrypted)
        assertEquals("test-migration-secret", store.readToken())
        assertEquals(encrypted, prefs.getString(CredentialStore.ENCRYPTED_TOKEN, null))
    }

    @Test
    fun testEncryptionUsesFreshIvAndCorruptPayloadFailsClosed() {
        val prefs = instrumentation.targetContext.getSharedPreferences(MainActivity.PREFS, Context.MODE_PRIVATE)
        store.saveToken("test-sensitive-value")
        val first = prefs.getString(CredentialStore.ENCRYPTED_TOKEN, null)
        store.saveToken("test-sensitive-value")
        assertNotEquals(first, prefs.getString(CredentialStore.ENCRYPTED_TOKEN, null))
        assertEquals("test-sensitive-value", store.readToken())
        assertFalse(prefs.all.values.contains("test-sensitive-value"))

        prefs.edit()
            .putString(CredentialStore.ENCRYPTED_TOKEN, "invalid-ciphertext")
            .putString("token", "must-not-be-used")
            .commit()
        try {
            store.readToken()
            fail("损坏密文不能回退明文")
        } catch (_: CredentialStoreException) {
            assertFalse(prefs.contains("token"))
        }
        store.saveToken("test-recovered-value")
        assertEquals("test-recovered-value", store.readToken())
    }
}
