"""First-run onboarding wizard for MOA Windows."""
from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox, QDialog, QFormLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout,
)
from core.agent.moa_agent import MOAAgent


class SetupWizardDialog(QDialog):
    def __init__(self, agent: MOAAgent, parent=None) -> None:
        super().__init__(parent)
        self.agent = agent
        self.setWindowTitle("MOA 초기 설정 마법사")
        self.setMinimumWidth(520)

        layout = QVBoxLayout(self)
        title = QLabel("MOA (My Own AI) 초기 설정")
        title.setObjectName("SectionTitle")
        layout.addWidget(title)

        hw_info = self.agent.model_manager.detect_hardware_and_recommend()
        hw = hw_info["hardware"]
        rec = hw_info["recommendation"]
        ollama_ok = self.agent.model_manager.backend.is_available()

        summary = QLabel(
            f"감지된 하드웨어:\n"
            f"• OS: {hw['os_version']}\n"
            f"• CPU: {hw['cpu_model']} ({hw['cpu_cores']}코어) | RAM: {hw['ram_total_gb']} GB\n"
            f"• GPU: {hw['gpu_name'] or '감지 안 됨'} (VRAM {hw['vram_total_gb']} GB)\n"
            f"• 권장 로컬 모델: {rec['recommended_model']} ({rec['quantization']}, ctx={rec['num_ctx']})\n"
            f"• Ollama 상태: {'연결됨' if ollama_ok else '미실행 (https://ollama.com 설치 후 실행)'}"
        )
        summary.setWordWrap(True)
        layout.addWidget(summary)

        form = QFormLayout()
        self.device_name_input = QLineEdit(self.agent.device_name)
        self.sync_secret_input = QLineEdit(self.agent.sync_node.shared_secret)
        self.sync_secret_input.setEchoMode(QLineEdit.Password)
        form.addRow("기기 이름:", self.device_name_input)
        form.addRow("P2P 동기화 암호키:", self.sync_secret_input)
        layout.addLayout(form)

        self.screen_consent = QCheckBox("화면 캡처 및 UI 요소 인식 권한에 동의합니다 (외부 전송 없음, 로컬 처리)")
        self.screen_consent.setChecked(True)
        self.auto_consent = QCheckBox("고위험 작업(파일 삭제/대량 이동/모델 변경) 실행 전 항상 사용자 승인을 받습니다")
        self.auto_consent.setChecked(True)
        self.auto_consent.setEnabled(False)
        layout.addWidget(self.screen_consent)
        layout.addWidget(self.auto_consent)

        save_btn = QPushButton("설정 완료 및 MOA 시작")
        save_btn.clicked.connect(self._apply)
        layout.addWidget(save_btn)

    def _apply(self) -> None:
        self.agent.device_name = self.device_name_input.text().strip() or self.agent.device_name
        self.agent.sync_node.device_name = self.agent.device_name
        new_secret = self.sync_secret_input.text().strip()
        if new_secret:
            self.agent.sync_node.shared_secret = new_secret
        self.accept()
