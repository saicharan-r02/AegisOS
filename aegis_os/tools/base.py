from abc import ABC, abstractmethod
from typing import Any

from pydantic import BaseModel, Field, ValidationError


class ToolResult(BaseModel):
    success: bool = Field(description="True if the tool completed its intended action.")
    output: str = Field(
        default="",
        description="Human-readable output for the agent to reason about.",
    )
    error: str | None = Field(
        default=None,
        description="Structured error message if success=False. None if success=True.",
    )
    metadata: dict[str, Any] = Field(
        default_factory=dict,
        description="Additional structured data (line counts, file sizes, exit codes, etc.).",
    )

    @classmethod
    def ok(cls, output: str, metadata: dict[str, Any] | None = None) -> "ToolResult":
        return cls(success=True, output=output, metadata=metadata or {})

    @classmethod
    def fail(cls, error: str, metadata: dict[str, Any] | None = None) -> "ToolResult":
        return cls(success=False, output="", error=error, metadata=metadata or {})


class BaseAegisTool(ABC):
    name: str
    description: str
    args_schema: type[BaseModel]
    parallel_safe: bool = False

    def run(self, raw_args: dict[str, Any]) -> ToolResult:
        try:
            validated_args = self.args_schema.model_validate(raw_args)
        except ValidationError as exc:
            error_details = "; ".join(
                f"Field '{'.'.join(str(location) for location in e['loc'])}': {e['msg']}"
                for e in exc.errors()
            )
            return ToolResult.fail(
                error=(
                    f"[ValidationError] Tool '{self.name}' received invalid arguments. "
                    f"Errors: {error_details}. "
                    f"Please correct the arguments and retry."
                ),
                metadata={"validation_errors": exc.errors()},
            )

        try:
            return self._execute(validated_args)
        except Exception as exc:  # noqa: BLE001
            return ToolResult.fail(
                error=(
                    f"[ExecutionError] Tool '{self.name}' encountered an unexpected error: "
                    f"{type(exc).__name__}: {exc}"
                )
            )

    @abstractmethod
    def _execute(self, args: Any) -> ToolResult:
        ...
