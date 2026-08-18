from enum import StrEnum


class EventType(StrEnum):
    RUN_STARTED = "run_started"
    RUN_COMPLETED = "run_completed"
    USER_GOAL = "user_goal"
    DECISION = "decision"
    TOOLS_CONSIDERED = "tools_considered"
    TOOL_SELECTED = "tool_selected"
    PERMISSION_CHECK = "permission_check"
    ACTION = "action"
    RESULT = "result"
    EVALUATION = "evaluation"
    LLM_CALL = "llm_call"


class StepType(StrEnum):
    USER_GOAL = "USER_GOAL"
    DECISION = "DECISION"
    TOOLS_CONSIDERED = "TOOLS_CONSIDERED"
    TOOL_SELECTED = "TOOL_SELECTED"
    PERMISSION_CHECK = "PERMISSION_CHECK"
    ACTION = "ACTION"
    RESULT = "RESULT"
    EVALUATION = "EVALUATION"
    LLM_CALL = "LLM_CALL"


class RunStatus(StrEnum):
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"
    BLOCKED = "blocked"
    UNKNOWN = "unknown"


class FailureKind(StrEnum):
    MODEL_ERROR = "MODEL_ERROR"
    TOOL_ERROR = "TOOL_ERROR"
    AUTHORIZATION_DENIED = "AUTHORIZATION_DENIED"
    TIMEOUT = "TIMEOUT"
    INVALID_OUTPUT = "INVALID_OUTPUT"
    POLICY_REJECTION = "POLICY_REJECTION"
    UNKNOWN_ERROR = "UNKNOWN_ERROR"


class CapturePolicy(StrEnum):
    NONE = "NONE"
    METADATA_ONLY = "METADATA_ONLY"
    REDACTED = "REDACTED"
    FULL = "FULL"


EVENT_TO_STEP: dict[EventType, StepType] = {
    EventType.USER_GOAL: StepType.USER_GOAL,
    EventType.DECISION: StepType.DECISION,
    EventType.TOOLS_CONSIDERED: StepType.TOOLS_CONSIDERED,
    EventType.TOOL_SELECTED: StepType.TOOL_SELECTED,
    EventType.PERMISSION_CHECK: StepType.PERMISSION_CHECK,
    EventType.ACTION: StepType.ACTION,
    EventType.RESULT: StepType.RESULT,
    EventType.EVALUATION: StepType.EVALUATION,
    EventType.LLM_CALL: StepType.LLM_CALL,
}

SEMANTIC_EVENT_TYPES = frozenset(EVENT_TO_STEP.keys())
