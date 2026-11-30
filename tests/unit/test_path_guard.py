from pathlib import Path

import pytest

from aegis_os.sandbox.path_guard import PathTraversalError, validate_path


class TestValidPathsAreAccepted:
    def test_simple_relative_path(self, tmp_workspace: Path) -> None:
        result=validate_path("file.py",tmp_workspace)
        assert result==tmp_workspace/"file.py"

    def test_nested_relative_path(self,tmp_workspace: Path) -> None:
        result=validate_path("src/kernel/state.py",tmp_workspace)
        assert result==tmp_workspace/"src"/"kernel"/"state.py"

    def test_absolute_path_within_workspace(self,tmp_workspace: Path) -> None:
        target=tmp_workspace/"aegis_os"/"tools"/"base.py"
        result=validate_path(target,tmp_workspace)
        assert result==target

    def test_workspace_root_itself(self,tmp_workspace: Path) -> None:
        result=validate_path(".",tmp_workspace)
        assert result==tmp_workspace

    def test_dot_in_middle_of_path_normalizes(self,tmp_workspace: Path) -> None:
        result=validate_path("src/./tools/base.py",tmp_workspace)
        assert result==tmp_workspace/"src"/"tools"/"base.py"


class TestPathTraversalAttacksAreBlocked:
    def test_simple_double_dot_escape(self,tmp_workspace: Path) -> None:
        with pytest.raises(PathTraversalError):
            validate_path("../../etc/passwd",tmp_workspace)

    def test_nested_double_dot_escape(self,tmp_workspace: Path) -> None:
        with pytest.raises(PathTraversalError):
            validate_path("src/../../../etc/shadow",tmp_workspace)

    def test_absolute_path_outside_workspace(self,tmp_workspace: Path) -> None:
        with pytest.raises(PathTraversalError):
            validate_path("/etc/passwd",tmp_workspace)

    def test_windows_style_traversal(self,tmp_workspace: Path) -> None:
        with pytest.raises(PathTraversalError):
            validate_path("..\\..\\Windows\\System32",tmp_workspace)

    def test_traversal_to_parent_only(self,tmp_workspace: Path) -> None:
        with pytest.raises(PathTraversalError):
            validate_path("..",tmp_workspace)

    def test_env_file_access_attempt(self,tmp_workspace: Path) -> None:
        with pytest.raises(PathTraversalError):
            validate_path("../../.env",tmp_workspace)

class TestPathTraversalErrorContainsUsefulInfo:
    def test_error_message_contains_attempted_path(self,tmp_workspace: Path) -> None:
        with pytest.raises(PathTraversalError) as exc_info:
            validate_path("../../etc/passwd",tmp_workspace)
        assert "../../etc/passwd" in str(exc_info.value)

    def test_error_message_contains_workspace(self,tmp_workspace: Path) -> None:
        with pytest.raises(PathTraversalError) as exc_info:
            validate_path("../../etc/passwd",tmp_workspace)
        assert str(tmp_workspace.resolve()) in str(exc_info.value)

    def test_error_is_permission_error_subclass(self,tmp_workspace: Path) -> None:
        with pytest.raises(PermissionError):
            validate_path("../../etc/passwd",tmp_workspace)

class TestWorkspaceRootValidation:
    def test_relative_workspace_root_raises_value_error(self,tmp_path: Path) -> None:
        with pytest.raises(ValueError,match="absolute path"):
            validate_path("file.py",Path("relative/path"))
