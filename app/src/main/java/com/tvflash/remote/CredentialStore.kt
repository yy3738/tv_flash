package com.tvflash.remote

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.nio.charset.StandardCharsets
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

class CredentialStoreException(message: String, cause: Throwable? = null) : Exception(message, cause)

class CredentialStore(context: Context) {
    private val prefs = context.applicationContext.getSharedPreferences(
        MainActivity.PREFS,
        Context.MODE_PRIVATE,
    )

    fun readToken(): String = synchronized(LOCK) {
        val encrypted = prefs.getString(ENCRYPTED_TOKEN, null)
        if (encrypted == null) {
            val legacy = prefs.getString(LEGACY_TOKEN, "").orEmpty()
            if (legacy.isNotEmpty()) saveToken(legacy)
            return@synchronized legacy
        }
        try {
            val decoded = Base64.decode(encrypted, Base64.NO_WRAP)
            require(decoded.size > IV_BYTES + GCM_TAG_BYTES) { "密文长度错误" }
            val cipher = Cipher.getInstance(TRANSFORMATION)
            cipher.init(
                Cipher.DECRYPT_MODE,
                getOrCreateKey(),
                GCMParameterSpec(GCM_TAG_BITS, decoded, 0, IV_BYTES),
            )
            val plaintext = cipher.doFinal(decoded, IV_BYTES, decoded.size - IV_BYTES)
            String(plaintext, StandardCharsets.UTF_8)
        } catch (e: Exception) {
            prefs.edit().putBoolean(KEY_INVALID, true).remove(LEGACY_TOKEN).apply()
            throw CredentialStoreException("令牌需要重新配置", e)
        }
    }

    fun saveToken(token: String) {
        synchronized(LOCK) {
            if (token.isEmpty()) {
                clearTokenLocked()
                return
            }
            if (prefs.getBoolean(KEY_INVALID, false)) {
                deleteKey()
                prefs.edit().remove(KEY_INVALID).apply()
            }
            val encoded = try {
                encrypt(token)
            } catch (e: Exception) {
                throw CredentialStoreException("无法安全保存令牌", e)
            }
            check(
                prefs.edit()
                    .putString(ENCRYPTED_TOKEN, encoded)
                    .remove(LEGACY_TOKEN)
                    .remove(KEY_INVALID)
                    .commit(),
            ) { "令牌保存失败" }
        }
    }

    fun hasToken(): Boolean =
        !prefs.getBoolean(KEY_INVALID, false) && (
            !prefs.getString(ENCRYPTED_TOKEN, "").isNullOrEmpty() ||
                !prefs.getString(LEGACY_TOKEN, "").isNullOrEmpty()
        )

    fun clearToken() {
        synchronized(LOCK) { clearTokenLocked() }
    }

    private fun clearTokenLocked() {
        check(
            prefs.edit()
                .remove(ENCRYPTED_TOKEN)
                .remove(LEGACY_TOKEN)
                .remove(KEY_INVALID)
                .commit(),
        ) { "令牌清除失败" }
    }

    private fun encrypt(token: String): String {
        val cipher = Cipher.getInstance(TRANSFORMATION)
        cipher.init(Cipher.ENCRYPT_MODE, getOrCreateKey())
        val payload = cipher.iv + cipher.doFinal(token.toByteArray(StandardCharsets.UTF_8))
        return Base64.encodeToString(payload, Base64.NO_WRAP)
    }

    private fun getOrCreateKey(): SecretKey {
        val keyStore = KeyStore.getInstance(ANDROID_KEY_STORE).apply { load(null) }
        if (keyStore.containsAlias(KEY_ALIAS)) {
            val existing = keyStore.getKey(KEY_ALIAS, null)
            if (existing is SecretKey) return existing
            keyStore.deleteEntry(KEY_ALIAS)
        }
        val generator = KeyGenerator.getInstance(
            KeyProperties.KEY_ALGORITHM_AES,
            ANDROID_KEY_STORE,
        )
        generator.init(
            KeyGenParameterSpec.Builder(
                KEY_ALIAS,
                KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT,
            )
                .setKeySize(256)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .build(),
        )
        return generator.generateKey()
    }

    private fun deleteKey() {
        val keyStore = KeyStore.getInstance(ANDROID_KEY_STORE).apply { load(null) }
        if (keyStore.containsAlias(KEY_ALIAS)) keyStore.deleteEntry(KEY_ALIAS)
    }

    companion object {
        const val ENCRYPTED_TOKEN = "token_encrypted_v1"
        private const val LEGACY_TOKEN = "token"
        private const val KEY_INVALID = "token_key_invalid"
        private const val ANDROID_KEY_STORE = "AndroidKeyStore"
        private const val KEY_ALIAS = "tvflash_device_token_v1"
        private const val TRANSFORMATION = "AES/GCM/NoPadding"
        private const val IV_BYTES = 12
        private const val GCM_TAG_BYTES = 16
        private const val GCM_TAG_BITS = 128
        private val LOCK = Any()
    }
}
