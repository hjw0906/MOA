package com.moa.agent.sync

import com.moa.agent.data.MoaMemoryItem
import com.moa.agent.security.MoaSecurity
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.io.OutputStreamWriter
import java.net.HttpURLConnection
import java.net.URL
import java.time.Instant

class MoaSyncClient(
    private val deviceId: String,
    private val deviceName: String,
    private val platform: String,
    private val sharedSecret: String
) {
    suspend fun syncWithPeer(endpointUrl: String, memories: List<MoaMemoryItem>): Result<String> =
        withContext(Dispatchers.IO) {
            runCatching {
                val recordsArr = JSONArray()
                memories.forEach { m ->
                    recordsArr.put(
                        JSONObject().apply {
                            put("record_id", "mem:${m.id}")
                            put("category", "long_term_memory")
                            put("payload", JSONObject().apply {
                                put("memory_id", m.id)
                                put("tier", m.tier.name.lowercase())
                                put("title", m.title)
                                put("content", m.content)
                                put("importance", m.importance)
                            })
                            put("updated_at", m.updatedAt)
                            put("source_device", deviceId)
                            put("deleted", false)
                        }
                    )
                }

                val key = MoaSecurity.deriveSyncKey(sharedSecret)
                val (nonceB64, ctB64) = MoaSecurity.encryptAesGcm(
                    key,
                    recordsArr.toString().toByteArray(Charsets.UTF_8),
                    deviceId.toByteArray(Charsets.UTF_8)
                )
                val macHex = MoaSecurity.signEnvelope(sharedSecret, deviceId, nonceB64, ctB64)

                val envelope = JSONObject().apply {
                    put("protocol_version", "moa-sync-1.0")
                    put("sender_device_id", deviceId)
                    put("sender_name", deviceName)
                    put("sender_platform", platform)
                    put("sent_at", Instant.now().toString())
                    put("nonce_b64", nonceB64)
                    put("ciphertext_b64", ctB64)
                    put("mac_hex", macHex)
                }

                val url = URL("${endpointUrl.trimEnd('/')}/moa/sync")
                val conn = (url.openConnection() as HttpURLConnection).apply {
                    requestMethod = "POST"
                    connectTimeout = 4000
                    readTimeout = 5000
                    doOutput = true
                    setRequestProperty("Content-Type", "application/json")
                }
                OutputStreamWriter(conn.outputStream, Charsets.UTF_8).use {
                    it.write(envelope.toString())
                }
                val code = conn.responseCode
                val body = (if (code in 200..299) conn.inputStream else conn.errorStream)
                    ?.bufferedReader()?.readText().orEmpty()
                conn.disconnect()
                if (code !in 200..299) {
                    error("HTTP $code: $body")
                }
                "암호화 P2P 동기화 성공 (${memories.size}건 전송)"
            }
        }
}
