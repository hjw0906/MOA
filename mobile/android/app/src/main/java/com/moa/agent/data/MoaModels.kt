package com.moa.agent.data

import java.time.Instant
import java.util.UUID

enum class RiskLevel { LOW, MEDIUM, HIGH, CRITICAL }
enum class MemoryTier(val label: String) {
    SHORT_TERM("단기 기억"),
    WORKING("작업 기억"),
    LONG_TERM("장기 기억"),
    USER_PROFILE("사용자 프로필"),
    PROCEDURAL("절차 기억")
}

data class MoaChatItem(
    val id: String = UUID.randomUUID().toString(),
    val sender: String,
    val content: String,
    val timestamp: String = Instant.now().toString()
)

data class MoaTaskItem(
    val id: String = "task_${UUID.randomUUID().toString().take(8)}",
    val command: String,
    val summary: String,
    val status: String,
    val riskLevel: RiskLevel = RiskLevel.LOW,
    val detail: String = "",
    val updatedAt: String = Instant.now().toString()
)

data class MoaModelItem(
    val modelId: String,
    val displayName: String,
    val runtime: String,
    val sizeGb: Double,
    val supportsVision: Boolean,
    val installed: Boolean,
    val recommendedFor: String
)

data class MoaMemoryItem(
    val id: String = "mem_${UUID.randomUUID().toString().take(8)}",
    val tier: MemoryTier,
    val title: String,
    val content: String,
    val importance: Int = 3,
    val updatedAt: String = Instant.now().toString()
)

data class MoaPeerDevice(
    val deviceId: String,
    val name: String,
    val platform: String,
    val endpointUrl: String,
    val aiStatus: String = "online",
    val lastSynced: String = "미동기화"
)

data class MoaApprovalRequest(
    val id: String = UUID.randomUUID().toString(),
    val title: String,
    val detail: String,
    val riskLevel: RiskLevel,
    val doubleConfirm: Boolean,
    val onApproved: () -> Unit,
    val onDenied: () -> Unit = {}
)

data class HardwareSummary(
    val modelName: String,
    val totalRamGb: Double,
    val isTablet: Boolean,
    val recommendedModel: String
)
