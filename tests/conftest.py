import sys
from pathlib import Path

import pytest

_PROJECT_ROOT = Path(__file__).parent.parent.resolve()
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0,str(_PROJECT_ROOT))

@pytest.fixture
def tmp_workspace(tmp_path: Path) -> Path:
    workspace=tmp_path/"workspace"
    workspace.mkdir()
    return workspace


@pytest.fixture(autouse=True)
def fresh_analyze_limit()->None:
    """The analyze rate limit is process wide, so one test must not use up the next one's."""
    from aegis_os.pr_pilot_access import reset_analyze_limit

    reset_analyze_limit()
