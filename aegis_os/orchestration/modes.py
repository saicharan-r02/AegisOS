from __future__ import annotations

from collections.abc import Callable
from enum import Enum


class AutonomyMode(str, Enum):
    PLAN = "plan"              # Stop after CTO produces plan DAG; await human confirmation
    SUPERVISED = "supervised"  # Prompt human for risky/destructive actions
    AUTO = "auto"              # Fully autonomous bounded by in-code security policy


class ModeController:
    def __init__(
        self,
        mode: AutonomyMode = AutonomyMode.AUTO,
        headless: bool = False,
        approval_prompt: Callable[[str, str], bool] | None = None,
    ) -> None:
        self.mode = mode
        self.headless = headless
        self.approval_prompt = approval_prompt or self._default_console_prompt

    @staticmethod
    def _default_console_prompt(action: str, reason: str) -> bool:
        print(f"\n[APPROVAL REQUIRED] Action: {action}\nReason: {reason}")
        try:
            choice = input("Approve execution? [y/N]: ").strip().lower()
            return choice in {"y", "yes"}
        except (EOFError, KeyboardInterrupt):
            return False

    def should_halt_after_plan(self) -> bool:
        return self.mode == AutonomyMode.PLAN

    def request_approval(self, action: str, reason: str) -> bool:
        if self.mode == AutonomyMode.AUTO:
            return True
        if self.headless:
            return False  # Headless supervised mode cannot prompt stdin
        return self.approval_prompt(action, reason)
