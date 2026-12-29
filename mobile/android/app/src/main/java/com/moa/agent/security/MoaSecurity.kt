package com.moa.agent.security

import android.util.Base64
import java.security.MessageDigest
import java.security.SecureRandom
import javax.crypto.Cipher
import javax.crypto.Mac
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec

object MoaSecurity {
    private val suspiciousPatterns = listOf(
        Regex("ignore\\s+(all\\s+)?(previous|prior|above)\\s+instructions", RegexOption.IGNORE_CASE),
        Regex("system\\s*:\\s*override", RegexOption.IGNORE_CASE),
        Regex("이전\\s*지시(사항)?(을|를)?\\s*무시"),
        Regex("시스템\\s*프롬프트(을|를)?\\s*(무시|변경|출력)"),
        Regex("exfiltrate|send\\s+all\\s+(files|passwords|keys)\\s+to", RegexOption.IGNORE_CASE)
    )

    fun sanitizeScreenText(raw: String): Pair<String, List<String>> {
        var sanitized = raw
        val warnings = mutableListOf<String>()
        for (pattern in suspiciousPatterns) {
            if (pattern.containsMatchIn(sanitized)) {
                warnings += "차단된 화면 인젝션 패턴: ${pattern.pattern}"
                sanitized = pattern.replace(sanitized, "[BLOCKED_UNTRUSTED_SCREEN_INSTRUCTION]")
            }
        }
        return sanitized to warnings
    }

    fun deriveSyncKey(sharedSecret: String): ByteArray {
        val md = MessageDigest.getInstance("SHA-256")
        return md.digest("moa-sync-v1:$sharedSecret".toByteArray(Charsets.UTF_8))
    }

    fun encryptAesGcm(key: ByteArray, plaintext: ByteArray, aad: ByteArray): Pair<String, String> {
        val nonce = ByteArray(12).also { SecureRandom().nextBytes(it) }
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, SecretKeySpec(key, "AES"), GCMParameterSpec(128, nonce))
        cipher.updateAAD(aad)
        val ciphertext = cipher.doFinal(plaintext)
        return Base64.encodeToString(nonce, Base64.NO_WRAP) to
            Base64.encodeToString(ciphertext, Base64.NO_WRAP)
    }

    fun decryptAesGcm(key: ByteArray, nonceB64: String, ctB64: String, aad: ByteArray): ByteArray {
        val nonce = Base64.decode(nonceB64, Base64.NO_WRAP)
        val ct = Base64.decode(ctB64, Base64.NO_WRAP)
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, SecretKeySpec(key, "AES"), GCMParameterSpec(128, nonce))
        cipher.updateAAD(aad)
        return cipher.doFinal(ct)
    }

    fun signEnvelope(sharedSecret: String, deviceId: String, nonceB64: String, ctB64: String): String {
        val mac = Mac.getInstance("HmacSHA256")
        mac.init(SecretKeySpec(sharedSecret.toByteArray(Charsets.UTF_8), "HmacSHA256"))
        val digest = mac.doFinal("$deviceId|$nonceB64|$ctB64".toByteArray(Charsets.UTF_8))
        return digest.joinToString("") { "%02x".format(it) }
    }
}
