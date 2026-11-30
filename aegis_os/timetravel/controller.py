from __future__ import annotations

from pathlib import Path

from aegis_os.kernel.checkpoint import CheckpointStore
from aegis_os.kernel.state import AgentState
from aegis_os.timetravel.shadow import ShadowBranchManager


class TimeTravelController:
    def __init__(
        self,
        workspace_root: Path,
        checkpoint_store: CheckpointStore | None = None,
        shadow_mgr: ShadowBranchManager | None = None,
    ) -> None:
        self.workspace_root = Path(workspace_root).resolve()
        self.checkpoint_store = checkpoint_store or CheckpointStore(
            self.workspace_root / ".aegis" / "checkpoints.db"
        )
        self.shadow_mgr = shadow_mgr or ShadowBranchManager(self.workspace_root)

    def checkpoint(self, state: AgentState) -> int:
        cid = self.checkpoint_store.save_checkpoint(state)
        self.shadow_mgr.commit_step(
            session_id=state.session_id,
            step_index=state.current_step_index,
            message=f"Aegis step {state.current_step_index}: {state.active_role.value if state.active_role else 'INIT'}",
        )
        return cid

    def rollback(self, session_id: str, target_step_index: int) -> tuple[AgentState, str]:
        restored_state = self.checkpoint_store.rollback_to_step(session_id, target_step_index)

        # Close store on Windows before rollback so open SQLite handles do not lock
        # workspace files replaced by git reset or snapshot restore.
        db_path = self.checkpoint_store.db_path
        self.checkpoint_store.close()

        try:
            fs_ok, fs_msg = self.shadow_mgr.restore_step(session_id, target_step_index)
        finally:
            # Reopen so the store is still usable after rollback
            self.checkpoint_store = CheckpointStore(db_path)

        summary = f"Agent state restored to step {target_step_index}. {fs_msg}"
        return restored_state, summary

    def rewind(
        self, target_step_index: int, session_id: str | None = None
    ) -> tuple[AgentState, str]:
        if not session_id:
            missions = self.checkpoint_store.list_missions()
            if not missions:
                raise RuntimeError("No recorded missions found in checkpoint store.")
            session_id = missions[0]["session_id"]

        return self.rollback(session_id, target_step_index)
