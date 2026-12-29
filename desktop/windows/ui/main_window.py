"""MOA Windows Desktop Main Window (PySide6) — 7 Screens + Approval Modal + Emergency Stop."""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject, Qt, Signal, QTimer
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget, QMainWindow, QMessageBox,
    QProgressBar, QPushButton, QSpinBox, QStackedWidget, QTableWidget, QTableWidgetItem,
    QTextEdit, QVBoxLayout, QWidget,
)

from core.agent.moa_agent import MOAAgent
from desktop.windows.automation.controller import WindowsController
from desktop.windows.automation.vision import WindowsVisionSystem
from shared.protocols.sync_protocol import SYNC_CATEGORIES
from shared.schemas.models import ApprovalRequest, DevicePeer, MemoryTier, TaskPlan, TaskStep
from .setup_wizard import SetupWizardDialog
from .theme import MOA_DARK_QSS


class AgentSignals(QObject):
    chat_append = Signal(str)
    step_updated = Signal(object, object)
    task_finished = Signal(object)
    approval_requested = Signal(object)
    pull_progress = Signal(str, float)
    status_message = Signal(str)


class ApprovalDialog(QDialog):
    def __init__(self, req: ApprovalRequest, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("MOA 작업 승인 요청")
        self.setMinimumWidth(460)
        layout = QVBoxLayout(self)

        header = QLabel(f"[{req.risk_level.upper()}] {req.action_title}")
        header.setObjectName("SectionTitle")
        layout.addWidget(header)

        reason = QLabel(f"사유: {req.reason}")
        reason.setWordWrap(True)
        layout.addWidget(reason)

        detail = QTextEdit()
        detail.setReadOnly(True)
        detail.setPlainText(req.action_detail)
        detail.setMaximumHeight(140)
        layout.addWidget(detail)

        self.double_box: Optional[QCheckBox] = None
        if req.double_confirm:
            self.double_box = QCheckBox("이 작업은 되돌리기 어렵거나 민감합니다. 내용을 확인했으며 실행에 동의합니다.")
            layout.addWidget(self.double_box)

        btns = QHBoxLayout()
        deny_btn = QPushButton("거부 (취소)")
        deny_btn.setObjectName("SecondaryButton")
        deny_btn.clicked.connect(self.reject)
        allow_btn = QPushButton("승인 및 실행")
        allow_btn.clicked.connect(self._on_approve)
        btns.addWidget(deny_btn)
        btns.addWidget(allow_btn)
        layout.addLayout(btns)

    def _on_approve(self) -> None:
        if self.double_box is not None and not self.double_box.isChecked():
            QMessageBox.warning(self, "이중 확인 필요", "민감한 작업입니다. 확인 체크박스를 선택해 주세요.")
            return
        self.accept()


class MoaMainWindow(QMainWindow):
    def __init__(self, agent: MOAAgent) -> None:
        super().__init__()
        self.agent = agent
        self.setWindowTitle("MOA — My Own AI (Windows)")
        self.resize(1240, 800)
        self.setStyleSheet(MOA_DARK_QSS)

        self.vision = WindowsVisionSystem(
            self.agent.data_dir / "captures", self.agent.model_manager
        )
        self.controller = WindowsController(
            self.agent.data_dir / "workspace", self.vision, self.agent.approval
        )
        self.controller.register_tools(self.agent.tools)

        self.signals = AgentSignals()
        self.signals.chat_append.connect(self._append_chat)
        self.signals.step_updated.connect(self._on_step_updated)
        self.signals.task_finished.connect(self._on_task_finished)
        self.signals.approval_requested.connect(self._show_approval_modal)
        self.signals.pull_progress.connect(self._on_pull_progress)
        self.signals.status_message.connect(lambda m: self.statusBar().showMessage(m, 5000))

        self._approval_event = threading.Event()
        self._approval_result = False
        self.agent.approval.set_callback(self._thread_safe_approval)

        try:
            self.sync_port = self.agent.sync_node.start_server()
        except Exception:
            self.sync_port = 0

        self.attached_image: Optional[str] = None
        self._nav_buttons: list[QPushButton] = []
        self._build_ui()
        self._refresh_all_views()

        marker = self.agent.data_dir / ".onboarded"
        if not marker.exists():
            QTimer.singleShot(250, self._run_setup_wizard)

    def _run_setup_wizard(self) -> None:
        wiz = SetupWizardDialog(self.agent, self)
        if wiz.exec() == QDialog.Accepted:
            self.vision.consent_granted = wiz.screen_consent.isChecked()
            (self.agent.data_dir / ".onboarded").write_text("ok", encoding="utf-8")
            self._refresh_all_views()

    def _thread_safe_approval(self, req: ApprovalRequest) -> bool:
        self._approval_event.clear()
        self._approval_result = False
        self.signals.approval_requested.emit(req)
        self._approval_event.wait()
        return self._approval_result

    def _show_approval_modal(self, req: ApprovalRequest) -> None:
        dlg = ApprovalDialog(req, self)
        self._approval_result = dlg.exec() == QDialog.Accepted
        self._approval_event.set()

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(228)
        s_lay = QVBoxLayout(sidebar)
        s_lay.setContentsMargins(14, 18, 14, 16)
        s_lay.setSpacing(6)

        brand = QLabel("MOA")
        brand.setObjectName("BrandTitle")
        sub = QLabel("My Own AI · Distributed Local OS")
        sub.setObjectName("BrandSubtitle")
        s_lay.addWidget(brand)
        s_lay.addWidget(sub)
        s_lay.addSpacing(14)

        pages = [
            ("홈", 0), ("AI 대화", 1), ("작업 관리", 2), ("모델 관리", 3),
            ("기억 관리", 4), ("기기 · 동기화", 5), ("설정 · 보안", 6),
        ]
        for label, idx in pages:
            btn = QPushButton(label)
            btn.setObjectName("NavButton")
            btn.clicked.connect(lambda _=False, i=idx: self._switch_page(i))
            s_lay.addWidget(btn)
            self._nav_buttons.append(btn)

        s_lay.addStretch(1)
        self.emergency_btn = QPushButton("긴급 정지 (EMERGENCY STOP)")
        self.emergency_btn.setObjectName("EmergencyStop")
        self.emergency_btn.clicked.connect(self._toggle_emergency_stop)
        s_lay.addWidget(self.emergency_btn)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_home_page())
        self.stack.addWidget(self._build_chat_page())
        self.stack.addWidget(self._build_tasks_page())
        self.stack.addWidget(self._build_models_page())
        self.stack.addWidget(self._build_memory_page())
        self.stack.addWidget(self._build_devices_page())
        self.stack.addWidget(self._build_settings_page())

        root.addWidget(sidebar)
        root.addWidget(self.stack, 1)
        self._switch_page(0)

    def _switch_page(self, idx: int) -> None:
        self.stack.setCurrentIndex(idx)
        for i, btn in enumerate(self._nav_buttons):
            btn.setProperty("active", i == idx)
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        self._refresh_all_views()

    def _toggle_emergency_stop(self) -> None:
        if not self.agent.approval.is_stopped:
            self.agent.approval.trigger_emergency_stop()
            self.emergency_btn.setText("정지 해제 (RESUME MOA)")
            self.signals.status_message.emit("긴급 정지가 활성화되어 모든 자동화가 중단되었습니다.")
        else:
            self.agent.approval.reset_emergency_stop()
            self.emergency_btn.setText("긴급 정지 (EMERGENCY STOP)")
            self.signals.status_message.emit("긴급 정지가 해제되었습니다.")

    def _build_home_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(14)
        title = QLabel("MOA 대시보드")
        title.setObjectName("SectionTitle")
        lay.addWidget(title)

        cards = QHBoxLayout()
        self.home_ai_card = QLabel("AI 상태 확인 중...")
        self.home_ai_card.setWordWrap(True)
        self.home_hw_card = QLabel("하드웨어 탐지 중...")
        self.home_hw_card.setWordWrap(True)
        self.home_sync_card = QLabel("기기 동기화 상태...")
        self.home_sync_card.setWordWrap(True)
        for lbl in (self.home_ai_card, self.home_hw_card, self.home_sync_card):
            f = QFrame()
            f.setObjectName("Card")
            fl = QVBoxLayout(f)
            fl.addWidget(lbl)
            cards.addWidget(f)
        lay.addLayout(cards)

        quick_row = QHBoxLayout()
        for label, cmd in [
            ("화면 분석하기", "이 화면에 무엇이 있는지 설명해 줘."),
            ("다운로드 문서 정리", "다운로드 폴더를 정리하고 문서 파일만 따로 모아 줘."),
            ("브라우저 열기", "인터넷 브라우저를 실행해 줘."),
            ("열린 창 확인", "현재 열린 창 목록을 확인해 줘."),
        ]:
            b = QPushButton(label)
            b.setObjectName("SecondaryButton")
            b.clicked.connect(lambda _=False, c=cmd: self._run_quick_command(c))
            quick_row.addWidget(b)
        lay.addLayout(quick_row)

        lay.addWidget(QLabel("최근 작업 내역"))
        self.home_recent_list = QListWidget()
        lay.addWidget(self.home_recent_list, 1)
        return w

    def _run_quick_command(self, cmd: str) -> None:
        self._switch_page(1)
        self.chat_input.setText(cmd)
        self._send_chat()

    def _build_chat_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(10)

        top = QHBoxLayout()
        title = QLabel("AI 에이전트 대화")
        title.setObjectName("SectionTitle")
        self.voice_toggle = QCheckBox("음성 응답(TTS) 활성화")
        self.voice_toggle.toggled.connect(lambda checked: self.agent.voice.set_enabled(checked))
        top.addWidget(title)
        top.addStretch(1)
        top.addWidget(self.voice_toggle)
        lay.addLayout(top)

        self.chat_view = QTextEdit()
        self.chat_view.setReadOnly(True)
        lay.addWidget(self.chat_view, 3)

        self.step_trace = QTextEdit()
        self.step_trace.setReadOnly(True)
        self.step_trace.setMaximumHeight(130)
        self.step_trace.setPlaceholderText("실행 중인 작업 계획 및 도구 호출 내역이 여기에 표시됩니다.")
        lay.addWidget(self.step_trace, 1)

        input_row = QHBoxLayout()
        self.chat_input = QLineEdit()
        self.chat_input.setPlaceholderText("MOA에게 자연어로 명령하세요 (예: 다운로드 폴더의 문서 파일만 정리해 줘)")
        self.chat_input.returnPressed.connect(self._send_chat)

        attach_btn = QPushButton("이미지/파일 첨부")
        attach_btn.setObjectName("SecondaryButton")
        attach_btn.clicked.connect(self._attach_file)

        mic_btn = QPushButton("음성 입력")
        mic_btn.setObjectName("SecondaryButton")
        mic_btn.clicked.connect(self._voice_listen)

        send_btn = QPushButton("실행 / 전송")
        send_btn.clicked.connect(self._send_chat)

        input_row.addWidget(self.chat_input, 1)
        input_row.addWidget(attach_btn)
        input_row.addWidget(mic_btn)
        input_row.addWidget(send_btn)
        lay.addLayout(input_row)
        return w

    def _attach_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "이미지 또는 파일 선택")
        if path:
            self.attached_image = path
            self.signals.status_message.emit(f"첨부됨: {Path(path).name}")

    def _voice_listen(self) -> None:
        self.agent.voice.set_enabled(True)
        self.voice_toggle.setChecked(True)
        self.signals.status_message.emit("음성을 듣는 중...")

        def _worker():
            text = self.agent.voice.listen_once()
            if text:
                self.chat_input.setText(text)
                self.signals.status_message.emit(f"음성 인식 완료: {text}")
            else:
                self.signals.status_message.emit("음성 입력 장치를 사용할 수 없거나 음성이 감지되지 않았습니다.")

        threading.Thread(target=_worker, daemon=True).start()

    def _send_chat(self) -> None:
        text = self.chat_input.text().strip()
        if not text:
            return
        self.chat_input.clear()
        self.step_trace.clear()
        self._append_chat(f"나: {text}")
        img = self.attached_image
        self.attached_image = None

        def _worker():
            plan = self.agent.run_command(
                text,
                image_path=img,
                on_step_update=lambda p, s: self.signals.step_updated.emit(p, s),
            )
            self.signals.task_finished.emit(plan)

        threading.Thread(target=_worker, daemon=True).start()

    def _append_chat(self, text: str) -> None:
        self.chat_view.append(text + "\n")

    def _on_step_updated(self, _plan: TaskPlan, step: TaskStep) -> None:
        self.step_trace.append(f"[단계 {step.index}] {step.title} ({step.tool_name}) -> {step.status}")

    def _on_task_finished(self, plan: TaskPlan) -> None:
        self._append_chat(f"MOA [{plan.status}]:\n{plan.final_report}")
        self._refresh_tasks_table()
        self._refresh_home()

    def _build_tasks_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(24, 20, 24, 20)
        title = QLabel("작업 관리")
        title.setObjectName("SectionTitle")
        lay.addWidget(title)

        self.tasks_table = QTableWidget(0, 5)
        self.tasks_table.setHorizontalHeaderLabels(["작업 ID", "명령", "요약", "상태", "시각"])
        self.tasks_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        lay.addWidget(self.tasks_table, 1)

        cancel_btn = QPushButton("선택 작업 중단")
        cancel_btn.setObjectName("SecondaryButton")
        cancel_btn.clicked.connect(self._cancel_selected_task)
        lay.addWidget(cancel_btn, alignment=Qt.AlignRight)
        return w

    def _cancel_selected_task(self) -> None:
        row = self.tasks_table.currentRow()
        if row >= 0:
            tid = self.tasks_table.item(row, 0).text()
            self.agent.executor.cancel_task(tid)
            self.signals.status_message.emit(f"작업 {tid} 중단 요청됨")

    def _build_models_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(24, 20, 24, 20)
        title = QLabel("로컬 AI 모델 관리")
        title.setObjectName("SectionTitle")
        lay.addWidget(title)

        self.model_hw_label = QLabel()
        self.model_hw_label.setWordWrap(True)
        lay.addWidget(self.model_hw_label)

        self.models_table = QTableWidget(0, 6)
        self.models_table.setHorizontalHeaderLabels(
            ["모델 ID", "크기/양자화", "비전", "권장 VRAM", "설치 상태", "비고"]
        )
        self.models_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        lay.addWidget(self.models_table, 1)

        self.pull_bar = QProgressBar()
        self.pull_bar.setValue(0)
        lay.addWidget(self.pull_bar)

        ctrl = QHBoxLayout()
        select_btn = QPushButton("활성 모델로 선택")
        select_btn.clicked.connect(self._select_model)
        install_btn = QPushButton("모델 설치 (승인)")
        install_btn.clicked.connect(self._install_selected_model)
        delete_btn = QPushButton("모델 삭제 (승인)")
        delete_btn.setObjectName("SecondaryButton")
        delete_btn.clicked.connect(self._delete_selected_model)
        bench_btn = QPushButton("성능 테스트")
        bench_btn.setObjectName("SecondaryButton")
        bench_btn.clicked.connect(self._benchmark_model)
        ctrl.addWidget(select_btn)
        ctrl.addWidget(install_btn)
        ctrl.addWidget(delete_btn)
        ctrl.addWidget(bench_btn)
        lay.addLayout(ctrl)

        params = QHBoxLayout()
        self.temp_spin = QDoubleSpinBox()
        self.temp_spin.setRange(0.0, 1.5)
        self.temp_spin.setSingleStep(0.1)
        self.temp_spin.setValue(0.3)
        self.ctx_spin = QSpinBox()
        self.ctx_spin.setRange(512, 32768)
        self.ctx_spin.setSingleStep(512)
        self.ctx_spin.setValue(4096)
        save_params = QPushButton("모델 설정 저장")
        save_params.setObjectName("SecondaryButton")
        save_params.clicked.connect(self._save_model_params)
        params.addWidget(QLabel("Temperature:"))
        params.addWidget(self.temp_spin)
        params.addWidget(QLabel("Context Length:"))
        params.addWidget(self.ctx_spin)
        params.addWidget(save_params)
        params.addStretch(1)
        lay.addLayout(params)
        return w

    def _selected_model_id(self) -> Optional[str]:
        row = self.models_table.currentRow()
        return self.models_table.item(row, 0).text() if row >= 0 else None

    def _select_model(self) -> None:
        mid = self._selected_model_id()
        if mid:
            self.agent.model_manager.set_active_model(mid)
            self.signals.status_message.emit(f"활성 모델 변경: {mid}")
            self._refresh_home()

    def _install_selected_model(self) -> None:
        mid = self._selected_model_id()
        if not mid:
            return
        def _worker():
            ok = self.agent.model_manager.install_model(
                mid, progress_cb=lambda st, pct: self.signals.pull_progress.emit(st, pct)
            )
            self.signals.status_message.emit(f"모델 {mid} 설치 완료" if ok else f"모델 {mid} 설치 취소/실패")
        threading.Thread(target=_worker, daemon=True).start()

    def _delete_selected_model(self) -> None:
        mid = self._selected_model_id()
        if not mid:
            return
        def _worker():
            ok = self.agent.model_manager.delete_model(mid)
            self.signals.status_message.emit(f"모델 {mid} 삭제 완료" if ok else f"모델 {mid} 삭제 취소/실패")
        threading.Thread(target=_worker, daemon=True).start()

    def _benchmark_model(self) -> None:
        mid = self._selected_model_id() or self.agent.model_manager.active_model
        def _worker():
            res = self.agent.model_manager.benchmark(mid)
            if res.get("ok"):
                self.signals.status_message.emit(
                    f"벤치마크 [{mid}]: {res['tokens_per_sec']} tok/s ({res['elapsed_sec']}s)"
                )
            else:
                self.signals.status_message.emit(f"벤치마크 실패: {res.get('error')}")
        threading.Thread(target=_worker, daemon=True).start()

    def _on_pull_progress(self, status: str, pct: float) -> None:
        self.pull_bar.setValue(int(pct))
        self.pull_bar.setFormat(f"{status} ({pct:.1f}%)")

    def _save_model_params(self) -> None:
        mid = self._selected_model_id() or self.agent.model_manager.active_model
        self.agent.model_manager.update_model_settings(mid, self.temp_spin.value(), self.ctx_spin.value())
        self.signals.status_message.emit(f"{mid} 파라미터 저장됨")

    def _build_memory_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(24, 20, 24, 20)
        title = QLabel("5계층 기억 관리")
        title.setObjectName("SectionTitle")
        lay.addWidget(title)

        top = QHBoxLayout()
        self.mem_search = QLineEdit()
        self.mem_search.setPlaceholderText("기억 검색...")
        self.mem_search.textChanged.connect(self._refresh_memory_table)
        self.mem_tier_combo = QComboBox()
        self.mem_tier_combo.addItems(["전체"] + [t.value for t in MemoryTier])
        self.mem_tier_combo.currentTextChanged.connect(self._refresh_memory_table)
        top.addWidget(self.mem_search, 1)
        top.addWidget(self.mem_tier_combo)
        lay.addLayout(top)

        self.mem_table = QTableWidget(0, 5)
        self.mem_table.setHorizontalHeaderLabels(["ID", "계층", "제목", "내용", "중요도"])
        self.mem_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        lay.addWidget(self.mem_table, 1)

        add_row = QHBoxLayout()
        self.new_mem_title = QLineEdit()
        self.new_mem_title.setPlaceholderText("기억 제목")
        self.new_mem_content = QLineEdit()
        self.new_mem_content.setPlaceholderText("장기 기억 내용 입력")
        add_btn = QPushButton("기억 추가")
        add_btn.clicked.connect(self._add_memory)
        del_btn = QPushButton("선택 삭제")
        del_btn.setObjectName("SecondaryButton")
        del_btn.clicked.connect(self._delete_memory)
        dedup_btn = QPushButton("중복 정리")
        dedup_btn.setObjectName("SecondaryButton")
        dedup_btn.clicked.connect(self._dedup_memory)
        exp_btn = QPushButton("내보내기")
        exp_btn.setObjectName("SecondaryButton")
        exp_btn.clicked.connect(self._export_memory)
        add_row.addWidget(self.new_mem_title)
        add_row.addWidget(self.new_mem_content, 1)
        add_row.addWidget(add_btn)
        add_row.addWidget(del_btn)
        add_row.addWidget(dedup_btn)
        add_row.addWidget(exp_btn)
        lay.addLayout(add_row)
        return w

    def _add_memory(self) -> None:
        t = self.new_mem_title.text().strip()
        c = self.new_mem_content.text().strip()
        if not c:
            return
        self.agent.memory.create(MemoryTier.LONG_TERM, t or c[:30], c, importance=4)
        self.new_mem_title.clear()
        self.new_mem_content.clear()
        self._refresh_memory_table()

    def _delete_memory(self) -> None:
        row = self.mem_table.currentRow()
        if row >= 0:
            self.agent.memory.delete(self.mem_table.item(row, 0).text())
            self._refresh_memory_table()

    def _dedup_memory(self) -> None:
        removed = self.agent.memory.deduplicate()
        self.signals.status_message.emit(f"중복 기억 {removed}건 정리됨")
        self._refresh_memory_table()

    def _export_memory(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "기억 내보내기", "moa_memories.json", "JSON (*.json)")
        if path:
            Path(path).write_text(self.agent.memory.export_json(), encoding="utf-8")
            self.signals.status_message.emit(f"기억 내보내기 완료: {path}")

    def _build_devices_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(24, 20, 24, 20)
        title = QLabel("기기 관리 및 암호화 P2P 동기화")
        title.setObjectName("SectionTitle")
        lay.addWidget(title)

        self.local_node_lbl = QLabel()
        lay.addWidget(self.local_node_lbl)

        self.peers_table = QTableWidget(0, 5)
        self.peers_table.setHorizontalHeaderLabels(["기기 ID", "이름", "플랫폼", "LAN 주소", "AI 상태"])
        self.peers_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        lay.addWidget(self.peers_table, 1)

        form = QHBoxLayout()
        self.peer_name_in = QLineEdit()
        self.peer_name_in.setPlaceholderText("기기명 (예: Galaxy S26+)")
        self.peer_url_in = QLineEdit()
        self.peer_url_in.setPlaceholderText("http://192.168.0.15:8765")
        self.peer_plat_in = QComboBox()
        self.peer_plat_in.addItems(["android_phone", "android_tablet", "windows"])
        add_peer_btn = QPushButton("기기 페어링 추가")
        add_peer_btn.clicked.connect(self._add_peer)
        sync_now_btn = QPushButton("지금 동기화")
        sync_now_btn.clicked.connect(self._sync_all_peers)
        form.addWidget(self.peer_name_in)
        form.addWidget(self.peer_url_in, 1)
        form.addWidget(self.peer_plat_in)
        form.addWidget(add_peer_btn)
        form.addWidget(sync_now_btn)
        lay.addLayout(form)

        cat_row = QHBoxLayout()
        cat_row.addWidget(QLabel("동기화 대상:"))
        self.sync_cat_boxes: dict[str, QCheckBox] = {}
        for cat in SYNC_CATEGORIES:
            cb = QCheckBox(cat)
            cb.setChecked(True)
            cb.toggled.connect(self._update_sync_categories)
            self.sync_cat_boxes[cat] = cb
            cat_row.addWidget(cb)
        lay.addLayout(cat_row)
        return w

    def _add_peer(self) -> None:
        name = self.peer_name_in.text().strip()
        url = self.peer_url_in.text().strip()
        if not name or not url:
            return
        peer = DevicePeer(
            device_id=f"peer_{abs(hash(url)) % 1000000}",
            name=name,
            platform=self.peer_plat_in.currentText(),
            endpoint_url=url,
            shared_secret_hash="",
        )
        self.agent.sync_node.register_peer(peer)
        self.peer_name_in.clear()
        self.peer_url_in.clear()
        self._refresh_devices_table()

    def _sync_all_peers(self) -> None:
        peers = self.agent.sync_node.list_peers()
        if not peers:
            self.signals.status_message.emit("페어링된 기기가 없습니다.")
            return
        def _worker():
            ok_cnt = sum(1 for p in peers if self.agent.sync_node.sync_with_peer(p).get("ok"))
            self.signals.status_message.emit(
                f"P2P 동기화 완료: {ok_cnt}/{len(peers)}대 연결됨 (오프라인 큐: {self.agent.sync_node.pending_offline_count()})"
            )
        threading.Thread(target=_worker, daemon=True).start()

    def _update_sync_categories(self) -> None:
        self.agent.sync_node.enabled_categories = [
            cat for cat, cb in self.sync_cat_boxes.items() if cb.isChecked()
        ]

    def _build_settings_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(24, 20, 24, 20)
        title = QLabel("설정 · 보안 · 실행 감사 로그")
        title.setObjectName("SectionTitle")
        lay.addWidget(title)

        form = QFormLayout()
        self.autonomy_combo = QComboBox()
        self.autonomy_combo.addItems(["balanced", "strict", "autonomous_low_risk"])
        self.autonomy_combo.currentTextChanged.connect(
            lambda v: setattr(self.agent.policy, "autonomy_level", v)
        )
        form.addRow("자동화 권한 수준:", self.autonomy_combo)

        wiz_btn = QPushButton("초기 설정 마법사 다시 열기")
        wiz_btn.setObjectName("SecondaryButton")
        wiz_btn.clicked.connect(self._run_setup_wizard)
        form.addRow("초기 설정:", wiz_btn)
        lay.addLayout(form)

        lay.addWidget(QLabel("보안 및 실행 감사 로그 (최근 50건)"))
        self.audit_table = QTableWidget(0, 5)
        self.audit_table.setHorizontalHeaderLabels(["시각", "도구/액션", "상태", "위험도", "상세"])
        self.audit_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        lay.addWidget(self.audit_table, 1)
        return w

    def _refresh_all_views(self) -> None:
        self._refresh_home()
        self._refresh_tasks_table()
        self._refresh_models_table()
        self._refresh_memory_table()
        self._refresh_devices_table()
        self._refresh_audit_table()

    def _refresh_home(self) -> None:
        ollama_online = self.agent.model_manager.backend.is_available()
        self.home_ai_card.setText(
            f"활성 모델: {self.agent.model_manager.active_model}\n"
            f"로컬 런타임(Ollama): {'온라인' if ollama_online else '오프라인 (독립 폴백 모드)'}\n"
            f"권한 정책: {self.agent.policy.autonomy_level}"
        )
        info = self.agent.model_manager.detect_hardware_and_recommend()
        hw = info["hardware"]
        self.home_hw_card.setText(
            f"CPU: {hw['cpu_cores']}코어 | RAM: {hw['ram_available_gb']}/{hw['ram_total_gb']} GB\n"
            f"GPU: {hw['gpu_name'] or '미감지'} ({hw['vram_total_gb']} GB VRAM)\n"
            f"권장: {info['recommendation']['recommended_model']}"
        )
        peers = self.agent.sync_node.list_peers()
        self.home_sync_card.setText(
            f"기기 ID: {self.agent.device_id}\n"
            f"P2P 포트: {self.sync_port} (로컬 우선 암호화)\n"
            f"등록된 기기: {len(peers)}대 | 오프라인 큐: {self.agent.sync_node.pending_offline_count()}"
        )
        self.home_recent_list.clear()
        for t in self.agent.executor.history[:10]:
            self.home_recent_list.addItem(f"[{t.status}] {t.user_command} — {t.summary}")

    def _refresh_tasks_table(self) -> None:
        hist = self.agent.executor.history
        self.tasks_table.setRowCount(len(hist))
        for r, t in enumerate(hist):
            self.tasks_table.setItem(r, 0, QTableWidgetItem(t.task_id))
            self.tasks_table.setItem(r, 1, QTableWidgetItem(t.user_command))
            self.tasks_table.setItem(r, 2, QTableWidgetItem(t.summary))
            self.tasks_table.setItem(r, 3, QTableWidgetItem(t.status))
            self.tasks_table.setItem(r, 4, QTableWidgetItem(t.updated_at[:19]))

    def _refresh_models_table(self) -> None:
        info = self.agent.model_manager.detect_hardware_and_recommend()
        self.model_hw_label.setText(
            f"하드웨어 자동 추천: {info['recommendation']['recommended_model']} — {info['recommendation']['reason']}"
        )
        models = self.agent.model_manager.list_models()
        self.models_table.setRowCount(len(models))
        for r, m in enumerate(models):
            self.models_table.setItem(r, 0, QTableWidgetItem(m.model_id))
            self.models_table.setItem(r, 1, QTableWidgetItem(f"{m.parameter_size} / {m.quantization}"))
            self.models_table.setItem(r, 2, QTableWidgetItem("지원" if m.supports_vision else "텍스트"))
            self.models_table.setItem(r, 3, QTableWidgetItem(f"{m.min_vram_gb} GB"))
            self.models_table.setItem(r, 4, QTableWidgetItem("설치됨" if m.installed else "미설치"))
            self.models_table.setItem(r, 5, QTableWidgetItem(m.notes))

    def _refresh_memory_table(self) -> None:
        q = self.mem_search.text().strip()
        tier_sel = self.mem_tier_combo.currentText()
        tier = None if tier_sel == "전체" else tier_sel
        entries = self.agent.memory.search(q, tier=tier) if q else self.agent.memory.list_memories(tier=tier)
        self.mem_table.setRowCount(len(entries))
        for r, e in enumerate(entries):
            self.mem_table.setItem(r, 0, QTableWidgetItem(e.memory_id))
            self.mem_table.setItem(r, 1, QTableWidgetItem(e.tier))
            self.mem_table.setItem(r, 2, QTableWidgetItem(e.title))
            self.mem_table.setItem(r, 3, QTableWidgetItem(e.content[:120]))
            self.mem_table.setItem(r, 4, QTableWidgetItem(str(e.importance)))

    def _refresh_devices_table(self) -> None:
        self.local_node_lbl.setText(
            f"내 기기: {self.agent.device_name} ({self.agent.device_id}) · LAN Sync 포트: {self.sync_port}"
        )
        peers = self.agent.sync_node.list_peers()
        self.peers_table.setRowCount(len(peers))
        for r, p in enumerate(peers):
            self.peers_table.setItem(r, 0, QTableWidgetItem(p.device_id))
            self.peers_table.setItem(r, 1, QTableWidgetItem(p.name))
            self.peers_table.setItem(r, 2, QTableWidgetItem(p.platform))
            self.peers_table.setItem(r, 3, QTableWidgetItem(p.endpoint_url))
            self.peers_table.setItem(r, 4, QTableWidgetItem(p.ai_status))

    def _refresh_audit_table(self) -> None:
        logs = self.agent.audit.recent(50)
        self.audit_table.setRowCount(len(logs))
        for r, entry in enumerate(logs):
            self.audit_table.setItem(r, 0, QTableWidgetItem(entry.timestamp[:19]))
            self.audit_table.setItem(r, 1, QTableWidgetItem(entry.action))
            self.audit_table.setItem(r, 2, QTableWidgetItem(entry.status))
            self.audit_table.setItem(r, 3, QTableWidgetItem(entry.risk_level))
            self.audit_table.setItem(r, 4, QTableWidgetItem(entry.detail[:140]))

    def closeEvent(self, event) -> None:  # noqa: N802
        self.agent.sync_node.stop_server()
        super().closeEvent(event)
