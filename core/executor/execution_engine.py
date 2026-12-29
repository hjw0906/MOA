"""Multi-step Task Execution Engine with approval gating, retry, verification, and cancellation."""
from __future__ import annotations

import threading
from typing import Callable, Dict, List, Optional
from shared.schemas.models import (
    ApprovalRequest,
    RiskLevel,
    TaskPlan,
    TaskStatus,
    TaskStep,
    new_id,
    utc_now_iso,
)
from shared.tools.tool_interface import ToolRegistry, ToolResult
from core.security.approval import ApprovalManager, EmergencyStopError
from core.security.audit import AuditLogger
from core.security.permissions import PermissionPolicy


StepEventCallback = Callable[[TaskPlan, TaskStep], None]


class ExecutionEngine:
    def __init__(
        self,
        tool_registry: ToolRegistry,
        permission_policy: PermissionPolicy,
        approval_manager: ApprovalManager,
        audit_logger: Optional[AuditLogger] = None,
    ) -> None:
        self.tools = tool_registry
        self.policy = permission_policy
        self.approval = approval_manager
        self.audit = audit_logger
        self._cancel_flags: Dict[str, threading.Event] = {}
        self.history: List[TaskPlan] = []

    def cancel_task(self, task_id: str) -> None:
        flag = self._cancel_flags.get(task_id)
        if flag:
            flag.set()

    def execute_plan(
        self,
        plan: TaskPlan,
        on_step_update: Optional[StepEventCallback] = None,
    ) -> TaskPlan:
        cancel_event = threading.Event()
        self._cancel_flags[plan.task_id] = cancel_event
        plan.status = TaskStatus.RUNNING.value
        plan.updated_at = utc_now_iso()
        if plan not in self.history:
            self.history.insert(0, plan)

        completed_outputs: List[str] = []

        try:
            for step in plan.steps:
                self.approval.check_emergency_stop()
                if cancel_event.is_set():
                    step.status = TaskStatus.CANCELLED.value
                    plan.status = TaskStatus.CANCELLED.value
                    plan.final_report = "사용자에 의해 작업이 취소되었습니다."
                    return plan

                tool = self.tools.get(step.tool_name)
                if not tool or not tool.enabled:
                    step.status = TaskStatus.FAILED.value
                    step.error = f"도구 '{step.tool_name}'을(를) 사용할 수 없습니다."
                    plan.status = TaskStatus.FAILED.value
                    plan.final_report = step.error
                    if on_step_update:
                        on_step_update(plan, step)
                    return plan

                try:
                    req_apr, req_double, reason = self.policy.evaluate_action(
                        tool.name, tool.risk_level, step.arguments
                    )
                except PermissionError as perm_err:
                    step.status = TaskStatus.FAILED.value
                    step.error = str(perm_err)
                    plan.status = TaskStatus.FAILED.value
                    plan.final_report = str(perm_err)
                    if self.audit:
                        self.audit.record(tool.name, "blocked", str(perm_err), tool.risk_level.value)
                    return plan

                step.requires_approval = req_apr
                step.requires_double_confirm = req_double or tool.requires_double_confirm

                if step.requires_approval:
                    step.status = TaskStatus.AWAITING_APPROVAL.value
                    plan.status = TaskStatus.AWAITING_APPROVAL.value
                    if on_step_update:
                        on_step_update(plan, step)

                    apr = ApprovalRequest(
                        request_id=new_id("apr"),
                        task_id=plan.task_id,
                        step_id=step.step_id,
                        action_title=step.title,
                        action_detail=f"{step.description}\n도구: {tool.name}\n인자: {step.arguments}",
                        risk_level=tool.risk_level.value,
                        double_confirm=step.requires_double_confirm,
                        reason=reason,
                    )
                    approved = self.approval.request_approval(apr)
                    if not approved:
                        step.status = TaskStatus.CANCELLED.value
                        step.error = "사용자가 작업을 승인하지 않았습니다."
                        plan.status = TaskStatus.CANCELLED.value
                        plan.final_report = f"단계 '{step.title}'에서 사용자 승인 거부로 중단되었습니다."
                        if self.audit:
                            self.audit.record(tool.name, "denied", step.title, tool.risk_level.value)
                        if on_step_update:
                            on_step_update(plan, step)
                        return plan

                plan.status = TaskStatus.RUNNING.value
                step.status = TaskStatus.RUNNING.value
                step.started_at = utc_now_iso()
                if on_step_update:
                    on_step_update(plan, step)

                result = self._run_with_retry(tool.handler, step, cancel_event)
                step.finished_at = utc_now_iso()

                if result.success:
                    step.status = TaskStatus.VERIFYING.value
                    step.output = result.output
                    step.verification_note = (
                        "검증 완료" if result.verified else "실행 성공 (출력 확인됨)"
                    )
                    step.status = TaskStatus.COMPLETED.value
                    completed_outputs.append(f"[{step.index}. {step.title}] {result.output}")
                    if self.audit:
                        self.audit.record(
                            tool.name, "ok", result.output[:300], tool.risk_level.value
                        )
                else:
                    step.status = TaskStatus.FAILED.value
                    step.error = result.error or "알 수 없는 실행 오류"
                    plan.status = TaskStatus.FAILED.value
                    plan.final_report = f"단계 '{step.title}' 실패: {step.error}"
                    if self.audit:
                        self.audit.record(tool.name, "failed", step.error[:300], tool.risk_level.value)
                    if on_step_update:
                        on_step_update(plan, step)
                    return plan

                if on_step_update:
                    on_step_update(plan, step)

            plan.status = TaskStatus.COMPLETED.value
            plan.updated_at = utc_now_iso()
            plan.final_report = "\n".join(completed_outputs) if completed_outputs else "작업이 완료되었습니다."
            return plan

        except EmergencyStopError as stop_err:
            plan.status = TaskStatus.CANCELLED.value
            plan.final_report = str(stop_err)
            if self.audit:
                self.audit.record("emergency_stop", "halted", str(stop_err), RiskLevel.CRITICAL.value)
            return plan
        finally:
            self._cancel_flags.pop(plan.task_id, None)
            plan.updated_at = utc_now_iso()

    def _run_with_retry(
        self,
        handler: Callable[[Dict[str, object]], ToolResult],
        step: TaskStep,
        cancel_event: threading.Event,
    ) -> ToolResult:
        last_error = ""
        for attempt in range(step.max_retries + 1):
            self.approval.check_emergency_stop()
            if cancel_event.is_set():
                return ToolResult(success=False, output="", error="작업이 취소되었습니다.")
            try:
                res = handler(step.arguments)
                if res.success:
                    return res
                last_error = res.error or "Tool returned failure"
            except EmergencyStopError:
                raise
            except Exception as exc:
                last_error = str(exc)
            step.retries = attempt + 1
        return ToolResult(success=False, output="", error=last_error)
