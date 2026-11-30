from abc import ABC, abstractmethod
from pathlib import Path

from pydantic import BaseModel, Field

from aegis_os.sandbox.quotas import ExecutionQuota


class CommandResult(BaseModel):
    exit_code: int = Field(description="OS exit code. 0 is success, non-zero is failure.")
    stdout: str = Field(description="Captured standard output, potentially truncated.")
    stderr: str = Field(description="Captured standard error, potentially truncated.")
    timed_out: bool = Field(
        default=False,
        description="True if the process was forcefully killed due to timeout.",
    )
    output_truncated: bool = Field(
        default=False,
        description="True if combined stdout+stderr exceeded max_output_bytes.",
    )

    @property
    def success(self) -> bool:
        return self.exit_code == 0 and not self.timed_out

    @property
    def combined_output(self) -> str:
        parts = []
        if self.stdout.strip():
            parts.append(self.stdout)
        if self.stderr.strip():
            parts.append(f"[STDERR]\n{self.stderr}")
        return "\n".join(parts) if parts else "(no output)"


class SandboxExecutor(ABC):
    @abstractmethod
    def execute_command(
        self,
        command: str,
        cwd: Path | None = None,
        quota: ExecutionQuota | None = None,
    ) -> CommandResult:
        ...
