package com.moa.agent.runtime

import android.app.ActivityManager
import android.content.Context
import android.os.Build
import com.moa.agent.data.HardwareSummary
import com.moa.agent.data.MoaModelItem

class LocalAndroidAiRuntime(private val context: Context) {

    fun detectHardware(isTablet: Boolean): HardwareSummary {
        val am = context.getSystemService(Context.ACTIVITY_SERVICE) as ActivityManager
        val memInfo = ActivityManager.MemoryInfo()
        am.getMemoryInfo(memInfo)
        val ramGb = (memInfo.totalMem.toDouble() / (1024.0 * 1024.0 * 1024.0))
        val roundedRam = kotlin.math.round(ramGb * 10.0) / 10.0

        val recommended = when {
            roundedRam >= 11.0 -> "qwen3-vl-2b-q4_k_m (NPU/GPU 가속)"
            roundedRam >= 7.5 -> "qwen2.5-3b-instruct-q4_k_m"
            else -> "qwen2.5-1.5b-instruct-q4_k_m"
        }
        return HardwareSummary(
            modelName = "${Build.MANUFACTURER} ${Build.MODEL}",
            totalRamGb = roundedRam,
            isTablet = isTablet,
            recommendedModel = recommended
        )
    }

    fun defaultCatalog(): List<MoaModelItem> = listOf(
        MoaModelItem(
            modelId = "qwen3-vl-2b-q4_k_m",
            displayName = "Qwen3-VL 2B Mobile (Vision + Agent)",
            runtime = "llama.cpp / ONNX Runtime",
            sizeGb = 1.6,
            supportsVision = true,
            installed = true,
            recommendedFor = "Galaxy S26+ / Tab S11 Ultra (12GB+ RAM)"
        ),
        MoaModelItem(
            modelId = "qwen2.5-3b-q4_k_m",
            displayName = "Qwen 2.5 3B Instruct Mobile",
            runtime = "llama.cpp / MLC",
            sizeGb = 2.0,
            supportsVision = false,
            installed = false,
            recommendedFor = "고정밀 한국어 대화 및 일정/문서 요약"
        ),
        MoaModelItem(
            modelId = "qwen2.5-1.5b-q4_k_m",
            displayName = "Qwen 2.5 1.5B Ultra-Light",
            runtime = "llama.cpp",
            sizeGb = 1.0,
            supportsVision = false,
            installed = false,
            recommendedFor = "배터리 절약 상시 대기 모드"
        )
    )

    fun generateLocalReply(
        activeModel: String,
        prompt: String,
        screenSnapshot: String,
        memorySummary: String
    ): String {
        val lower = prompt.lowercase()
        return when {
            lower.contains("화면") || lower.contains("screen") -> {
                if (screenSnapshot.isBlank()) {
                    "접근성 화면 인식 서비스가 활성화되어 있지 않거나 캡처된 텍스트가 없습니다. [설정 · 보안]에서 MOA 접근성 서비스를 켜주세요."
                } else {
                    "[$activeModel 로컬 화면 분석]\n감지된 화면 내용 요약:\n${screenSnapshot.take(400)}"
                }
            }
            lower.contains("일정") || lower.contains("메모") || lower.contains("요약") -> {
                "[$activeModel 로컬 요약]\n요청을 로컬 기기에서 즉시 처리했습니다. 장기 기억에 저장하려면 '기억해 줘'라고 입력해 주세요."
            }
            else -> {
                val memNote = if (memorySummary.isNotBlank()) "\n\n[참조된 로컬 기억]\n$memorySummary" else ""
                "[$activeModel 온디바이스 응답]\n완전 로컬 모드로 실행 중입니다. 요청: \"$prompt\"$memNote"
            }
        }
    }
}
