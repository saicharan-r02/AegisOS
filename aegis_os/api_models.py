from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from aegis_os.kernel.state import MissionStatus, StepRecord


class MissionLaunchRequest(BaseModel):
    goal: str
    repo_url: str | None = None
    repo_branch: str | None = "main"
    issue_url: str | None = None
    failure_reason: str | None = None
    workspace: str = "."
    provider: Literal["nvidia"] = "nvidia"
    model: str | None = None
    max_repairs: int = 2
    max_steps: int = 60
    strategy: str = "adaptive"
    unsafe_local: bool = False


class MissionResponse(BaseModel):
    session_id: str
    goal: str
    status: MissionStatus
    current_step_index: int
    updated_at: str
    tokens_used: int = 0
    max_tokens: int = 0
    workspace: str | None = None
    repo_url: str | None = None
    strategy: str | None = None
    provider: str | None = None
    pr_url: str | None = None
    issue_url: str | None = None
    failure_reason: str | None = None


class MissionStatsResponse(BaseModel):
    total: int = 0
    completed: int = 0
    failed: int = 0
    aborted: int = 0
    running: int = 0
    paused: int = 0
    pending: int = 0
    total_steps: int = 0
    total_tokens: int = 0
    total_cost_usd: float = 0.0
    success_rate: float | None = None  # completed / finished missions; None until one finishes


class MissionListResponse(BaseModel):
    missions: list[MissionResponse]


class MissionStepsResponse(BaseModel):
    session_id: str
    steps: list[StepRecord]


class MissionDiffResponse(BaseModel):
    session_id: str
    diff: str
    files_changed: list[str] = Field(default_factory=list)


class AcceptanceItem(BaseModel):
    id: str
    description: str
    passed: bool
    evidence: str = ""


class AcceptanceCriteriaResponse(BaseModel):
    session_id: str
    criteria: list[AcceptanceItem] = Field(default_factory=list)


class ApprovalItem(BaseModel):
    approval_id: str
    session_id: str
    command: str
    reason: str
    timestamp: str
    status: str = "PENDING"


class ApprovalActionRequest(BaseModel):
    action: str


class KernelEventSchema(BaseModel):
    event_type: str
    payload: dict[str, Any]


class MissionControlActionResponse(BaseModel):
    session_id: str
    action: str
    success: bool
    message: str
class PRPilotAnalyzeRequest(BaseModel):
    issue_url: str = Field(max_length=500)
    github_username: str | None = Field(default=None, max_length=60)
    issue_text: str = Field(default="", max_length=100_000)
    provider: Literal["nvidia"] = "nvidia"
    model: str | None = Field(default=None, max_length=120)


class PRPilotGuideStepSchema(BaseModel):
    step_number: int
    title: str
    description: str
    command: str


class PRPilotAnalyzeResponse(BaseModel):
    owner: str
    repo: str
    issue_number: int
    issue_url: str
    github_username: str
    analysis: dict[str, Any] | None = None
    guide: list[PRPilotGuideStepSchema] = Field(default_factory=list)
    branch: str
    commit: str
    pr_title: str
    pr_body: str
    ai_error: str = ""
    fetched_from_github: bool = False
    default_branch: str = "main"
    files_read: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class PRPilotExecuteRequest(BaseModel):
    issue_url: str = Field(max_length=500)
    github_username: str = Field(default="", max_length=60)
    branch: str = Field(default="", max_length=100)
    commit_message: str = Field(default="", max_length=2_000)
    pr_title: str = Field(default="", max_length=300)
    pr_body: str = Field(default="", max_length=60_000)
    patch: str = Field(default="", max_length=400_000)
    tests: str = Field(default="", max_length=200_000)
    summary: str = Field(default="", max_length=10_000)
    root_cause: str = Field(default="", max_length=20_000)
    affected_files: list[str] = Field(default_factory=list, max_length=50)


class PRPilotConfigResponse(BaseModel):
    """What this server can do, as booleans only. No secret values."""

    llm_configured: bool
    github_token_configured: bool
    execute: Literal["token", "local", "disabled"]


class PRPilotExecuteResponse(BaseModel):
    status: str
    workspace_path: str
    branch: str
    commit_sha: str = ""
    changed_files: list[str] = Field(default_factory=list)
    tests_output: str = ""
    pr_url: str | None = None
    message: str = ""
