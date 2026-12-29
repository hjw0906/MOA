"""Approval workflow and global Emergency Stop (kill switch) controller."""
from __future__ import annotations

import threading
from typing import Callable, Optional
from shared.schemas.models import ApprovalRequest


class EmergencyStopError(RuntimeError):
    """Raised immediately when the user activates MOA's Emergency Stop."""


ApprovalCallback = Callable[[ApprovalRequest], bool]


class ApprovalManager:
    def __init__(self, callback: Optional[ApprovalCallback] = None) -> None:
        self._callback = callback
        self._emergency_stop = threading.Event()
        self.pending_requests: list[ApprovalRequest] = []

    def set_callback(self, callback: ApprovalCallback) -> None:
        self._callback = callback

    def trigger_emergency_stop(self) -> None:
        self._emergency_stop.set()

    def reset_emergency_stop(self) -> None:
        self._emergency_stop.clear()

    @property
    def is_stopped(self) -> bool:
        return self._emergency_stop.is_set()

    def check_emergency_stop(self) -> None:
        if self._emergency_stop.is_set():
            raise EmergencyStopError("MOA Emergency Stop is active. All automation halted.")

    def request_approval(self, req: ApprovalRequest) -> bool:
        self.check_emergency_stop()
        if self._callback is None:
            # Fail-closed: never auto-approve when no user confirmation handler exists
            return False
        self.pending_requests.append(req)
        try:
            approved = bool(self._callback(req))
            self.check_emergency_stop()
            return approved
        finally:
            if req in self.pending_requests:
                self.pending_requests.remove(req)
