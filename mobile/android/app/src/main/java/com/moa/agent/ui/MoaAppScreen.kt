package com.moa.agent.ui

import android.content.Intent
import android.provider.Settings
import android.speech.tts.TextToSpeech
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.moa.agent.accessibility.MoaAccessibilityService
import com.moa.agent.data.*
import com.moa.agent.runtime.LocalAndroidAiRuntime
import com.moa.agent.sync.MoaSyncClient
import kotlinx.coroutines.launch
import java.time.Instant
import java.util.Locale
import java.util.UUID

enum class MoaTab(val title: String, val icon: ImageVector) {
    HOME("홈", Icons.Default.Home),
    CHAT("AI 대화", Icons.Default.Chat),
    TASKS("작업", Icons.Default.Checklist),
    MODELS("모델", Icons.Default.Memory),
    MEMORY("기억", Icons.Default.Psychology),
    DEVICES("기기", Icons.Default.Devices),
    SETTINGS("설정", Icons.Default.Security)
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun MoaAppScreen() {
    val context = LocalContext.current
    val config = LocalConfiguration.current
    val isTablet = config.screenWidthDp >= 720
    val scope = rememberCoroutineScope()

    val runtime = remember { LocalAndroidAiRuntime(context) }
    val hardware = remember(isTablet) { runtime.detectHardware(isTablet) }
    val deviceId = remember { "and_${UUID.randomUUID().toString().take(8)}" }

    var selectedTab by remember { mutableStateOf(MoaTab.HOME) }
    var emergencyStopped by remember { mutableStateOf(false) }
    var voiceEnabled by remember { mutableStateOf(false) }
    var activeModel by remember { mutableStateOf("qwen3-vl-2b-q4_k_m") }
    var syncSecret by remember { mutableStateOf("moa-p2p-shared-secret") }
    var statusBanner by remember { mutableStateOf("로컬 온디바이스 AI 준비 완료") }
    var pendingApproval by remember { mutableStateOf<MoaApprovalRequest?>(null) }

    val chatItems = remember {
        mutableStateListOf(
            MoaChatItem(
                sender = "MOA",
                content = "안녕하세요! 완전 로컬 개인 AI 비서 MOA입니다. 기기: ${hardware.modelName} (${hardware.totalRamGb}GB RAM)"
            )
        )
    }
    val tasks = remember { mutableStateListOf<MoaTaskItem>() }
    val models = remember { mutableStateListOf<MoaModelItem>().apply { addAll(runtime.defaultCatalog()) } }
    val memories = remember {
        mutableStateListOf(
            MoaMemoryItem(
                tier = MemoryTier.USER_PROFILE,
                title = "기기 환경",
                content = "${hardware.modelName} (${if (isTablet) "Tablet" else "Smartphone"}) 로컬 우선 실행",
                importance = 4
            )
        )
    }
    val peers = remember {
        mutableStateListOf(
            MoaPeerDevice(
                deviceId = "pc_home_01",
                name = "Windows RTX 4060 Ti PC",
                platform = "windows",
                endpointUrl = "http://192.168.0.10:8765"
            )
        )
    }

    var tts by remember { mutableStateOf<TextToSpeech?>(null) }
    DisposableEffect(Unit) {
        val engine = TextToSpeech(context) { status ->
            if (status == TextToSpeech.SUCCESS) {
                tts?.language = Locale.KOREAN
            }
        }
        tts = engine
        onDispose { engine.shutdown() }
    }

    fun executeCommand(rawCmd: String) {
        val cmd = rawCmd.trim()
        if (cmd.isEmpty()) return
        if (emergencyStopped) {
            statusBanner = "긴급 정지 상태입니다. 상단에서 정지를 해제해 주세요."
            return
        }
        chatItems.add(MoaChatItem(sender = "나", content = cmd))
        val lower = cmd.lowercase()

        if (lower.contains("삭제") || lower.contains("전송") || lower.contains("결제") || lower.contains("문자")) {
            val critical = lower.contains("삭제") || lower.contains("결제")
            pendingApproval = MoaApprovalRequest(
                title = "민감 작업 실행 승인",
                detail = "요청 내용: $cmd\n위험 작업은 사용자 승인 없이 실행되지 않습니다.",
                riskLevel = if (critical) RiskLevel.CRITICAL else RiskLevel.HIGH,
                doubleConfirm = critical,
                onApproved = {
                    tasks.add(0, MoaTaskItem(command = cmd, summary = "승인된 보안 작업 완료", status = "completed", riskLevel = RiskLevel.HIGH))
                    chatItems.add(MoaChatItem(sender = "MOA", content = "사용자 승인을 확인하고 안전하게 작업을 기록/처리했습니다: $cmd"))
                },
                onDenied = {
                    tasks.add(0, MoaTaskItem(command = cmd, summary = "사용자 승인 거부", status = "cancelled", riskLevel = RiskLevel.HIGH))
                    chatItems.add(MoaChatItem(sender = "MOA", content = "작업 승인이 거부되어 중단되었습니다."))
                }
            )
            return
        }

        if (lower.contains("기억해") || lower.contains("메모")) {
            memories.add(0, MoaMemoryItem(tier = MemoryTier.LONG_TERM, title = cmd.take(24), content = cmd, importance = 4))
            tasks.add(0, MoaTaskItem(command = cmd, summary = "장기 기억 저장", status = "completed"))
            val reply = "장기 기억에 안전하게 저장했습니다."
            chatItems.add(MoaChatItem(sender = "MOA", content = reply))
            if (voiceEnabled) tts?.speak(reply, TextToSpeech.QUEUE_FLUSH, null, null)
            return
        }

        val memSummary = memories.take(3).joinToString("\n") { "- [${it.tier.label}] ${it.title}: ${it.content}" }
        val reply = runtime.generateLocalReply(activeModel, cmd, MoaAccessibilityService.latestScreenSnapshot, memSummary)
        tasks.add(0, MoaTaskItem(command = cmd, summary = "로컬 AI 처리 완료", status = "completed"))
        chatItems.add(MoaChatItem(sender = "MOA", content = reply))
        if (voiceEnabled) tts?.speak(reply.take(200), TextToSpeech.QUEUE_FLUSH, null, null)
    }

    pendingApproval?.let { req ->
        var checked by remember(req.id) { mutableStateOf(false) }
        AlertDialog(
            onDismissRequest = { req.onDenied(); pendingApproval = null },
            title = { Text("[${req.riskLevel}] ${req.title}", color = MoaText) },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(req.detail, color = MoaMuted)
                    if (req.doubleConfirm) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Checkbox(checked = checked, onCheckedChange = { checked = it })
                            Text("되돌리기 어려운 작업임을 확인했습니다.", fontSize = 12.sp, color = MoaText)
                        }
                    }
                }
            },
            confirmButton = {
                Button(
                    enabled = !req.doubleConfirm || checked,
                    onClick = { req.onApproved(); pendingApproval = null }
                ) { Text("승인") }
            },
            dismissButton = {
                OutlinedButton(onClick = { req.onDenied(); pendingApproval = null }) { Text("거부") }
            }
        )
    }

    val contentBlock: @Composable (Modifier) -> Unit = { mod ->
        Column(modifier = mod.fillMaxSize().background(MoaBg).padding(16.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth().padding(bottom = 12.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween
            ) {
                Column {
                    Text("MOA — ${selectedTab.title}", fontSize = 20.sp, fontWeight = FontWeight.Bold, color = MoaText)
                    Text(statusBanner, fontSize = 12.sp, color = MoaMuted)
                }
                Button(
                    colors = ButtonDefaults.buttonColors(containerColor = if (emergencyStopped) MoaPrimary else MoaDanger),
                    onClick = {
                        emergencyStopped = !emergencyStopped
                        statusBanner = if (emergencyStopped) "긴급 정지 활성화됨" else "긴급 정지 해제됨"
                    }
                ) { Text(if (emergencyStopped) "정지 해제" else "긴급 정지", color = MoaText) }
            }

            when (selectedTab) {
                MoaTab.HOME -> HomeTabView(hardware, activeModel, peers.size, tasks, onQuick = {
                    selectedTab = MoaTab.CHAT
                    executeCommand(it)
                })
                MoaTab.CHAT -> ChatTabView(
                    chatItems = chatItems,
                    voiceEnabled = voiceEnabled,
                    onVoiceToggle = { voiceEnabled = it },
                    onSend = { executeCommand(it) }
                )
                MoaTab.TASKS -> TasksTabView(tasks)
                MoaTab.MODELS -> ModelsTabView(
                    models = models,
                    activeModel = activeModel,
                    onSelect = { activeModel = it; statusBanner = "활성 모델 변경: $it" },
                    onToggleInstall = { item ->
                        pendingApproval = MoaApprovalRequest(
                            title = if (item.installed) "모델 삭제: ${item.modelId}" else "모델 설치: ${item.modelId}",
                            detail = "${item.displayName} (${item.sizeGb}GB, ${item.runtime})",
                            riskLevel = RiskLevel.HIGH,
                            doubleConfirm = false,
                            onApproved = {
                                val idx = models.indexOfFirst { it.modelId == item.modelId }
                                if (idx >= 0) models[idx] = item.copy(installed = !item.installed)
                                statusBanner = "${item.modelId} 상태 업데이트 완료"
                            }
                        )
                    }
                )
                MoaTab.MEMORY -> MemoryTabView(
                    memories = memories,
                    onAdd = { t, c -> memories.add(0, MoaMemoryItem(tier = MemoryTier.LONG_TERM, title = t, content = c)) },
                    onDelete = { id -> memories.removeAll { it.id == id } }
                )
                MoaTab.DEVICES -> DevicesTabView(
                    peers = peers,
                    syncSecret = syncSecret,
                    onSecretChange = { syncSecret = it },
                    onAddPeer = { name, url ->
                        peers.add(MoaPeerDevice("peer_${peers.size + 1}", name, "windows", url))
                    },
                    onSyncPeer = { peer ->
                        scope.launch {
                            statusBanner = "${peer.name}와 암호화 P2P 동기화 중..."
                            val client = MoaSyncClient(
                                deviceId = deviceId,
                                deviceName = hardware.modelName,
                                platform = if (isTablet) "android_tablet" else "android_phone",
                                sharedSecret = syncSecret
                            )
                            val res = client.syncWithPeer(peer.endpointUrl, memories.toList())
                            val idx = peers.indexOfFirst { it.deviceId == peer.deviceId }
                            if (res.isSuccess) {
                                if (idx >= 0) peers[idx] = peer.copy(lastSynced = Instant.now().toString().take(19))
                                statusBanner = res.getOrNull() ?: "동기화 완료"
                            } else {
                                statusBanner = "오프라인 큐에 보관됨 (${res.exceptionOrNull()?.message ?: "연결 불가"})"
                            }
                        }
                    }
                )
                MoaTab.SETTINGS -> SettingsTabView(
                    isAccessibilityOn = MoaAccessibilityService.isServiceRunning,
                    onOpenAccessibility = {
                        context.startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                    }
                )
            }
        }
    }

    if (isTablet) {
        Row(modifier = Modifier.fillMaxSize().background(MoaBg)) {
            NavigationRail(containerColor = MoaSidebar) {
                Spacer(Modifier.height(12.dp))
                Text("MOA", color = MoaAccent, fontWeight = FontWeight.Bold, fontSize = 18.sp)
                Spacer(Modifier.height(12.dp))
                MoaTab.entries.forEach { tab ->
                    NavigationRailItem(
                        selected = selectedTab == tab,
                        onClick = { selectedTab = tab },
                        icon = { Icon(tab.icon, contentDescription = tab.title) },
                        label = { Text(tab.title, fontSize = 11.sp) }
                    )
                }
            }
            contentBlock(Modifier.weight(1f))
        }
    } else {
        Scaffold(
            containerColor = MoaBg,
            bottomBar = {
                NavigationBar(containerColor = MoaSidebar) {
                    listOf(MoaTab.HOME, MoaTab.CHAT, MoaTab.TASKS, MoaTab.MODELS, MoaTab.DEVICES).forEach { tab ->
                        NavigationBarItem(
                            selected = selectedTab == tab,
                            onClick = { selectedTab = tab },
                            icon = { Icon(tab.icon, contentDescription = tab.title) },
                            label = { Text(tab.title, fontSize = 10.sp) }
                        )
                    }
                }
            },
            topBar = {
                Row(
                    modifier = Modifier.fillMaxWidth().background(MoaSidebar).padding(horizontal = 12.dp, vertical = 6.dp),
                    horizontalArrangement = Arrangement.End
                ) {
                    TextButton(onClick = { selectedTab = MoaTab.MEMORY }) { Text("기억 관리", color = MoaAccent) }
                    TextButton(onClick = { selectedTab = MoaTab.SETTINGS }) { Text("설정·보안", color = MoaAccent) }
                }
            }
        ) { inner -> contentBlock(Modifier.padding(inner)) }
    }
}

@Composable
private fun HomeTabView(hw: HardwareSummary, activeModel: String, peerCount: Int, tasks: List<MoaTaskItem>, onQuick: (String) -> Unit) {
    LazyColumn(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        item {
            Card(colors = CardDefaults.cardColors(containerColor = MoaSurface), shape = RoundedCornerShape(12.dp)) {
                Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Text("로컬 온디바이스 AI 상태", fontWeight = FontWeight.Bold, color = MoaAccent)
                    Text("기기: ${hw.modelName} (${hw.totalRamGb} GB RAM · ${if (hw.isTablet) "태블릿" else "스마트폰"})", color = MoaText)
                    Text("활성 모델: $activeModel | 권장: ${hw.recommendedModel}", color = MoaMuted)
                    Text("연결된 기기: ${peerCount}대 · 접근성 화면 인식: ${if (MoaAccessibilityService.isServiceRunning) "활성" else "대기"}", color = MoaMuted)
                }
            }
        }
        item {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(onClick = { onQuick("현재 화면에 무엇이 있는지 설명해 줘.") }) { Text("화면 분석") }
                OutlinedButton(onClick = { onQuick("오늘 해야 할 일 메모해 줘.") }) { Text("빠른 메모") }
            }
        }
        item { Text("최근 작업 (${tasks.size}건)", fontWeight = FontWeight.SemiBold, color = MoaText) }
        items(tasks.take(6)) { t ->
            Card(colors = CardDefaults.cardColors(containerColor = MoaSurface)) {
                Column(Modifier.fillMaxWidth().padding(12.dp)) {
                    Text("[${t.status}] ${t.command}", color = MoaText, fontWeight = FontWeight.Medium)
                    Text(t.summary, color = MoaMuted, fontSize = 12.sp)
                }
            }
        }
    }
}

@Composable
private fun ChatTabView(chatItems: List<MoaChatItem>, voiceEnabled: Boolean, onVoiceToggle: (Boolean) -> Unit, onSend: (String) -> Unit) {
    var input by remember { mutableStateOf("") }
    Column(Modifier.fillMaxSize()) {
        Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(bottom = 8.dp)) {
            Switch(checked = voiceEnabled, onCheckedChange = onVoiceToggle)
            Spacer(Modifier.width(8.dp))
            Text("음성 응답(TTS) 켜기", color = MoaMuted)
        }
        LazyColumn(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            items(chatItems) { item ->
                Card(colors = CardDefaults.cardColors(containerColor = if (item.sender == "나") MoaPrimary else MoaSurface)) {
                    Column(Modifier.fillMaxWidth().padding(12.dp)) {
                        Text(item.sender, fontWeight = FontWeight.Bold, fontSize = 12.sp, color = MoaAccent)
                        Text(item.content, color = MoaText)
                    }
                }
            }
        }
        Row(Modifier.fillMaxWidth().padding(top = 8.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedTextField(
                value = input,
                onValueChange = { input = it },
                modifier = Modifier.weight(1f),
                placeholder = { Text("MOA에게 명령 입력...") }
            )
            Button(onClick = { onSend(input); input = "" }) { Text("전송") }
        }
    }
}

@Composable
private fun TasksTabView(tasks: List<MoaTaskItem>) {
    LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        items(tasks) { t ->
            Card(colors = CardDefaults.cardColors(containerColor = MoaSurface)) {
                Column(Modifier.fillMaxWidth().padding(12.dp)) {
                    Text("${t.id} · ${t.status}", color = MoaAccent, fontSize = 12.sp)
                    Text(t.command, color = MoaText, fontWeight = FontWeight.Bold)
                    Text(t.summary, color = MoaMuted, fontSize = 12.sp)
                }
            }
        }
    }
}

@Composable
private fun ModelsTabView(models: List<MoaModelItem>, activeModel: String, onSelect: (String) -> Unit, onToggleInstall: (MoaModelItem) -> Unit) {
    LazyColumn(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        items(models) { m ->
            Card(colors = CardDefaults.cardColors(containerColor = MoaSurface)) {
                Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text(m.displayName, fontWeight = FontWeight.Bold, color = MoaText)
                    Text("${m.runtime} · ${m.sizeGb}GB · 비전: ${if (m.supportsVision) "지원" else "텍스트"}", color = MoaMuted, fontSize = 12.sp)
                    Text(m.recommendedFor, color = MoaAccent, fontSize = 12.sp)
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Button(enabled = m.installed, onClick = { onSelect(m.modelId) }) {
                            Text(if (activeModel == m.modelId) "활성 중" else "선택")
                        }
                        OutlinedButton(onClick = { onToggleInstall(m) }) {
                            Text(if (m.installed) "삭제 (승인)" else "설치 (승인)")
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun MemoryTabView(memories: List<MoaMemoryItem>, onAdd: (String, String) -> Unit, onDelete: (String) -> Unit) {
    var title by remember { mutableStateOf("") }
    var content by remember { mutableStateOf("") }
    Column(Modifier.fillMaxSize(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedTextField(value = title, onValueChange = { title = it }, modifier = Modifier.weight(1f), label = { Text("제목") })
            OutlinedTextField(value = content, onValueChange = { content = it }, modifier = Modifier.weight(1.5f), label = { Text("장기 기억 내용") })
            Button(onClick = { if (content.isNotBlank()) { onAdd(title.ifBlank { content.take(20) }, content); title = ""; content = "" } }) { Text("추가") }
        }
        LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            items(memories) { m ->
                Card(colors = CardDefaults.cardColors(containerColor = MoaSurface)) {
                    Row(Modifier.fillMaxWidth().padding(12.dp), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text("[${m.tier.label}] ${m.title}", color = MoaAccent, fontWeight = FontWeight.Bold)
                            Text(m.content, color = MoaText)
                        }
                        IconButton(onClick = { onDelete(m.id) }) { Icon(Icons.Default.Delete, contentDescription = "삭제", tint = MoaMuted) }
                    }
                }
            }
        }
    }
}

@Composable
private fun DevicesTabView(
    peers: List<MoaPeerDevice>,
    syncSecret: String,
    onSecretChange: (String) -> Unit,
    onAddPeer: (String, String) -> Unit,
    onSyncPeer: (MoaPeerDevice) -> Unit
) {
    var name by remember { mutableStateOf("") }
    var url by remember { mutableStateOf("http://192.168.0.10:8765") }
    Column(Modifier.fillMaxSize(), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        OutlinedTextField(value = syncSecret, onValueChange = onSecretChange, modifier = Modifier.fillMaxWidth(), label = { Text("P2P 공유 암호키 (Windows PC와 동일하게 설정)") })
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedTextField(value = name, onValueChange = { name = it }, modifier = Modifier.weight(1f), label = { Text("기기명") })
            OutlinedTextField(value = url, onValueChange = { url = it }, modifier = Modifier.weight(1.4f), label = { Text("LAN 주소") })
            Button(onClick = { if (name.isNotBlank() && url.isNotBlank()) { onAddPeer(name, url); name = "" } }) { Text("추가") }
        }
        LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            items(peers) { peer ->
                Card(colors = CardDefaults.cardColors(containerColor = MoaSurface)) {
                    Row(Modifier.fillMaxWidth().padding(12.dp), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text("${peer.name} (${peer.platform})", fontWeight = FontWeight.Bold, color = MoaText)
                            Text("${peer.endpointUrl} · 최근 동기화: ${peer.lastSynced}", color = MoaMuted, fontSize = 12.sp)
                        }
                        Button(onClick = { onSyncPeer(peer) }) { Text("동기화") }
                    }
                }
            }
        }
    }
}

@Composable
private fun SettingsTabView(isAccessibilityOn: Boolean, onOpenAccessibility: () -> Unit) {
    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Card(colors = CardDefaults.cardColors(containerColor = MoaSurface)) {
            Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("접근성 기반 로컬 화면 인식", fontWeight = FontWeight.Bold, color = MoaAccent)
                Text("현재 상태: ${if (isAccessibilityOn) "활성화됨" else "비활성화됨"}", color = MoaText)
                Text("모든 화면 텍스트는 외부 서버로 전송되지 않으며 프롬프트 인젝션 필터링 후 기기 내부에서만 처리됩니다.", color = MoaMuted, fontSize = 12.sp)
                Button(onClick = onOpenAccessibility) { Text("Android 접근성 설정 열기") }
            }
        }
        Card(colors = CardDefaults.cardColors(containerColor = MoaSurface)) {
            Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text("보안 정책 (최소 권한 & 승인 필수)", fontWeight = FontWeight.Bold, color = MoaAccent)
                Text("• 파일 삭제 / 결제 / 메시지 전송 / 모델 설치·삭제 시 항상 사용자 승인", color = MoaText)
                Text("• 상단 긴급 정지 버튼으로 모든 자동화 즉시 중단", color = MoaText)
                Text("• 암호화 P2P 로컬 네트워크 우선 동기화 (AES-256-GCM + HMAC-SHA256)", color = MoaText)
            }
        }
    }
}
