from __future__ import annotations

import atexit
import logging
import threading
import time
import uuid
from contextvars import ContextVar, Token
from datetime import UTC, datetime
from queue import Empty, Full, Queue
from typing import Any, Literal, Self

import httpx

logger = logging.getLogger("agent_flight_recorder")

_current_run: ContextVar[RunContext | None] = ContextVar("afr_current_run", default=None)


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex}"


class _Publisher:
    def __init__(
        self,
        endpoint: str,
        fail_open: bool = True,
        max_queue: int = 1000,
        batch_size: int = 20,
        flush_interval: float = 0.05,
        timeout: float = 0.5,
    ) -> None:
        self._url = endpoint.rstrip("/") + "/api/v1/events/batch"
        self._single = endpoint.rstrip("/") + "/api/v1/events"
        self.fail_open = fail_open
        self.max_queue = max_queue
        self.batch_size = batch_size
        self.flush_interval = flush_interval
        self.timeout = timeout
        self.dropped = 0
        self._queue: Queue[dict[str, Any]] = Queue(maxsize=max_queue)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="afr-publisher", daemon=True)
        self._thread.start()
        atexit.register(self.close)

    def publish(self, event: dict[str, Any]) -> None:
        try:
            self._queue.put_nowait(event)
        except Full:
            self.dropped += 1
            logger.warning("flight recorder queue full; dropping event %s", event.get("event_id"))

    def _run(self) -> None:
        while not self._stop.is_set():
            batch: list[dict[str, Any]] = []
            try:
                item = self._queue.get(timeout=self.flush_interval)
                batch.append(item)
            except Empty:
                continue
            while len(batch) < self.batch_size:
                try:
                    batch.append(self._queue.get_nowait())
                except Empty:
                    break
            self._send(batch)

    def _send(self, batch: list[dict[str, Any]]) -> None:
        try:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.post(self._url, json={"events": batch})
                if response.status_code >= 400:
                    logger.warning(
                        "flight recorder ingest failed: %s %s",
                        response.status_code,
                        response.text[:200],
                    )
        except Exception:
            if not self.fail_open:
                raise
            logger.warning("flight recorder unreachable; dropped %s events", len(batch), exc_info=False)

    def flush(self, timeout: float = 2.0) -> None:
        deadline = time.time() + timeout
        while not self._queue.empty() and time.time() < deadline:
            time.sleep(0.01)

    def close(self) -> None:
        self.flush()
        self._stop.set()


class ActionContext:
    def __init__(self, run: RunContext, tool: str, operation: str, **kwargs: Any) -> None:
        self._run = run
        self.tool = tool
        self.operation = operation
        self.kwargs = kwargs
        self.step_id = _new_id("step")
        self._started: datetime | None = None

    def __enter__(self) -> Self:
        self._started = _utc_now()
        self._run._emit(
            "action",
            step_id=self.step_id,
            data={
                "tool": self.tool,
                "operation": self.operation,
                "capture_policy": self.kwargs.get("capture_policy", "METADATA_ONLY"),
                "tool_version": self.kwargs.get("tool_version"),
                "input_metadata": self.kwargs.get("input_metadata") or {},
            },
            parent_step_id=self.kwargs.get("parent_step_id"),
        )
        return self

    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: object) -> Literal[False]:
        if exc is not None and self._run.recorder.fail_open:
            try:
                self.result(status="error", error_type=type(exc).__name__)
            except Exception:
                logger.warning("failed to record action error", exc_info=False)
        return False

    def result(
        self,
        status: str,
        *,
        error_type: str | None = None,
        output_metadata: dict[str, Any] | None = None,
        http_status: int | None = None,
        estimated_cost_usd: float | None = None,
        failure_kind: str | None = None,
    ) -> None:
        started = self._started or _utc_now()
        duration_ms = int((_utc_now() - started).total_seconds() * 1000)
        if failure_kind or status.lower() not in {"success", "ok", "allowed"}:
            if self._run._completion_status == "success":
                self._run._completion_status = "failed"
        self._run._emit(
            "result",
            step_id=_new_id("step"),
            parent_step_id=self.step_id,
            duration_ms=duration_ms,
            estimated_cost_usd=estimated_cost_usd,
            status=status,
            failure_kind=failure_kind,
            data={
                "tool": self.tool,
                "status": status,
                "error_type": error_type,
                "output_metadata": output_metadata or {},
                "http_status": http_status,
            },
        )


class RunContext:
    def __init__(
        self,
        recorder: FlightRecorder,
        *,
        agent: str,
        goal: str,
        run_id: str | None = None,
        agent_version: str | None = None,
        session_id: str | None = None,
        tenant_id: str | None = None,
        parent_run_id: str | None = None,
        trace_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        self.recorder = recorder
        self.agent = agent
        self.agent_version = agent_version
        self.goal = goal
        self.run_id = run_id or _new_id("run")
        self.session_id = session_id
        self.tenant_id = tenant_id
        self.parent_run_id = parent_run_id
        self.trace_id = trace_id
        self.metadata = metadata or {}
        self._seq = 0
        self._token: Token[RunContext | None] | None = None
        self._started = _utc_now()
        self._completion_status = "success"

    def __enter__(self) -> Self:
        self._token = _current_run.set(self)
        self._emit(
            "run_started",
            step_id=None,
            data={"goal": self.goal},
        )
        self.user_goal(self.goal)
        return self

    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: object) -> Literal[False]:
        status = "failed" if exc else self._completion_status
        failure_kind = None
        if exc is not None:
            failure_kind = "UNKNOWN_ERROR"
            status = "failed"
        duration_ms = int((_utc_now() - self._started).total_seconds() * 1000)
        self._emit(
            "run_completed",
            step_id=None,
            status=status,
            failure_kind=failure_kind,
            duration_ms=duration_ms,
            data={"goal": self.goal},
        )
        if self._token is not None:
            _current_run.reset(self._token)
        return False

    async def __aenter__(self) -> Self:
        return self.__enter__()

    async def __aexit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: object
    ) -> Literal[False]:
        return self.__exit__(exc_type, exc, tb)

    def _next_seq(self) -> int:
        self._seq += 1
        return self._seq

    def _emit(
        self,
        event_type: str,
        *,
        step_id: str | None,
        data: dict[str, Any],
        parent_step_id: str | None = None,
        duration_ms: int | None = None,
        estimated_cost_usd: float | None = None,
        status: str | None = None,
        failure_kind: str | None = None,
    ) -> str | None:
        sid = step_id
        sequence = None
        if event_type not in {"run_started", "run_completed"}:
            sequence = self._next_seq()
            sid = sid or _new_id("step")
        event: dict[str, Any] = {
            "event_id": _new_id("evt"),
            "run_id": self.run_id,
            "timestamp": _utc_now().isoformat(),
            "event_type": event_type,
            "tenant_id": self.tenant_id,
            "trace_id": self.trace_id,
            "agent": {"id": self.agent, "version": self.agent_version},
            "session_id": self.session_id,
            "parent_run_id": self.parent_run_id,
            "status": status,
            "failure_kind": failure_kind,
            "duration_ms": duration_ms,
            "estimated_cost_usd": estimated_cost_usd,
            "data": {k: v for k, v in data.items() if v is not None},
            "metadata": self.metadata,
        }
        if sid is not None:
            event["step"] = {
                "id": sid,
                "sequence": sequence,
                "parent_step_id": parent_step_id,
                "attempt": 0,
            }
        try:
            self.recorder._publisher.publish(event)
        except Exception:
            if not self.recorder.fail_open:
                raise
            logger.warning("flight recorder publish failed", exc_info=False)
        return sid

    def user_goal(self, goal: str) -> None:
        self._emit("user_goal", step_id=_new_id("step"), data={"goal": goal})

    def decision(
        self,
        summary: str,
        reason: str | None = None,
        confidence: float | None = None,
        decision_type: str | None = None,
    ) -> None:
        self._emit(
            "decision",
            step_id=_new_id("step"),
            data={
                "summary": summary,
                "reason": reason,
                "confidence": confidence,
                "decision_type": decision_type,
            },
        )

    def tools_considered(self, tools: list[dict[str, Any]]) -> None:
        normalized = []
        for item in tools:
            if isinstance(item, str):
                normalized.append({"tool": item, "status": "considered"})
            else:
                normalized.append(item)
        self._emit("tools_considered", step_id=_new_id("step"), data={"tools": normalized})

    def tool_selected(self, tool: str, reason: str | None = None, version: str | None = None) -> None:
        self._emit(
            "tool_selected",
            step_id=_new_id("step"),
            data={"tool": tool, "reason": reason, "version": version},
        )

    def permission_check(
        self,
        permission: str,
        result: str,
        *,
        resource: str | None = None,
        reason: str | None = None,
        policy: str | None = None,
        policy_version: str | None = None,
        failure_kind: str | None = None,
    ) -> None:
        decision = result
        if str(result).lower() in {"denied", "blocked"}:
            self._completion_status = "blocked"
        self._emit(
            "permission_check",
            step_id=_new_id("step"),
            status=result,
            failure_kind=failure_kind
            or ("AUTHORIZATION_DENIED" if str(result).lower() == "denied" else None),
            data={
                "permission": permission,
                "resource": resource,
                "decision": decision,
                "reason": reason,
                "policy": policy,
                "policy_version": policy_version,
            },
        )

    def action(self, tool: str, operation: str, **kwargs: Any) -> ActionContext:
        return ActionContext(self, tool, operation, **kwargs)

    def evaluate(
        self,
        outcome: str,
        success: bool,
        next_capability: str | None = None,
        estimated_cost_usd: float | None = None,
    ) -> None:
        self._emit(
            "evaluation",
            step_id=_new_id("step"),
            status="success" if success else "failed",
            estimated_cost_usd=estimated_cost_usd,
            data={"outcome": outcome, "success": success, "next_capability": next_capability},
        )
        if not success and self._completion_status == "success":
            self._completion_status = "failed"

    def llm_call(
        self,
        model: str | None = None,
        provider: str | None = None,
        duration_ms: int | None = None,
        estimated_cost_usd: float | None = None,
    ) -> None:
        self._emit(
            "llm_call",
            step_id=_new_id("step"),
            duration_ms=duration_ms,
            estimated_cost_usd=estimated_cost_usd,
            data={"model": model, "provider": provider},
        )


class FlightRecorder:
    def __init__(
        self,
        endpoint: str = "http://127.0.0.1:8000",
        fail_open: bool = True,
        **publisher_kwargs: Any,
    ) -> None:
        self.endpoint = endpoint
        self.fail_open = fail_open
        self._publisher = _Publisher(endpoint, fail_open=fail_open, **publisher_kwargs)

    def run(
        self,
        agent: str,
        goal: str,
        **kwargs: Any,
    ) -> RunContext:
        parent = _current_run.get()
        if parent is not None and "parent_run_id" not in kwargs:
            kwargs["parent_run_id"] = parent.run_id
        return RunContext(self, agent=agent, goal=goal, **kwargs)

    def flush(self) -> None:
        try:
            self._publisher.flush()
        except Exception:
            if not self.fail_open:
                raise


recorder = FlightRecorder()
