import asyncio
import inspect
import uuid
from collections.abc import Callable, Coroutine
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from aegis_os.kernel.state import AgentRole, MissionStatus, StepRecord


class KernelEvent(BaseModel):
    model_config = ConfigDict(extra="ignore")

    event_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    event_type: str = Field(description="Dotted event identifier, e.g. 'mission.status_changed'")
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    session_id: str | None = None

class MissionStatusChangedEvent(KernelEvent):
    event_type: str = "mission.status_changed"
    old_status: MissionStatus
    new_status: MissionStatus
    goal: str

class StateTransitionEvent(KernelEvent):
    event_type: str = "state.transition"
    from_role: AgentRole | None
    to_role: AgentRole
    step_index: int

class StepStartedEvent(KernelEvent):
    event_type: str = "step.started"
    step: StepRecord

class StepCompletedEvent(KernelEvent):
    event_type: str = "step.completed"
    step: StepRecord

class ApprovalRequestedEvent(KernelEvent):
    event_type: str = "approval.requested"
    step_id: str
    action_type: str
    command_or_file: str
    justification: str

class LLMCallStartedEvent(KernelEvent):
    event_type: str = "llm.call_started"
    role: AgentRole
    provider: str | None = None
    model: str | None = None
    prompt_tokens: int = 0

class LLMCallCompletedEvent(KernelEvent):
    event_type: str = "llm.call_completed"
    role: AgentRole
    provider: str | None = None
    model: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float | None = None
    latency_ms: float = 0.0
    error: str | None = None

class LLMTokenEvent(KernelEvent):
    event_type: str = "llm.stream"
    role: AgentRole
    kind: str
    content: str = ""


class PROpenedEvent(KernelEvent):
    event_type: str = "pr.opened"
    pr_url: str
    branch: str
    owner: str = ""
    repo: str = ""

EventHandler = Callable[[KernelEvent], None] | Callable[[KernelEvent], Coroutine[Any, Any, None]]

def _resolve_event_key(event_type: type[KernelEvent] | str) -> str:
    if isinstance(event_type, str):
        return event_type
    if isinstance(event_type, type) and issubclass(event_type, BaseModel):
        field_info = event_type.model_fields.get("event_type")
        if field_info and field_info.default is not None:
            return str(field_info.default)
        return event_type.__name__
    return getattr(event_type, "event_type", getattr(event_type, "__name__", str(event_type)))


class EventBus:
    def __init__(self) -> None:
        self._subscribers: dict[str,list[EventHandler]] = {}
        self._history: list[KernelEvent] = []
        self._max_history: int = 1000

    def subscribe(self, event_type: type[KernelEvent] | str, handler: EventHandler) -> None:
        key = _resolve_event_key(event_type)
        if key not in self._subscribers:
            self._subscribers[key] = []
        if handler not in self._subscribers[key]:
            self._subscribers[key].append(handler)

    def unsubscribe(self, event_type: type[KernelEvent] | str, handler: EventHandler) -> None:
        key = _resolve_event_key(event_type)
        if key in self._subscribers and handler in self._subscribers[key]:
            self._subscribers[key].remove(handler)

    def clear(self) -> None:
        self._subscribers.clear()
        self._history.clear()

    def get_history(self, limit: int | None = None) -> list[KernelEvent]:
        history = list(reversed(self._history))
        return history[:limit] if limit else history

    def publish(self, event: KernelEvent) -> None:
        self._record_event(event)
        handlers=self._get_handlers(event)

        for handler in handlers:
            try:
                if inspect.iscoroutinefunction(handler):
                    try:
                        loop=asyncio.get_running_loop()
                        loop.create_task(handler(event))
                    except RuntimeError:
                        asyncio.run(handler(event))
                else:
                    handler(event)
            except Exception as exc:
                print(f"[EventBus Error] Handler {handler} failed for {event.event_type}: {exc}")

    async def publish_async(self, event: KernelEvent) -> None:
        self._record_event(event)
        handlers = self._get_handlers(event)

        for handler in handlers:
            try:
                if inspect.iscoroutinefunction(handler):
                    await handler(event)
                else:
                    handler(event)
            except Exception as exc:
                print(f"[EventBus Async Error] Handler {handler} failed for {event.event_type}: {exc}")

    def _record_event(self, event: KernelEvent) -> None:
        self._history.append(event)
        if len(self._history) > self._max_history:
            self._history.pop(0)

    def _get_handlers(self, event: KernelEvent) -> list[EventHandler]:
        specific_str = self._subscribers.get(event.event_type, [])
        specific_cls = self._subscribers.get(event.__class__.__name__, [])
        catchall = self._subscribers.get("*", [])

        seen: set[EventHandler] = set()
        handlers: list[EventHandler] = []
        for h in specific_str + specific_cls + catchall:
            if h not in seen:
                seen.add(h)
                handlers.append(h)
        return handlers
