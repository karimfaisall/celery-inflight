import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from helpers import Git  # noqa: E402


@pytest.fixture
def git(tmp_path):
    return Git(tmp_path)
