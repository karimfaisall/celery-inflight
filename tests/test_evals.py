import sys
from pathlib import Path

import pytest

from celery_inflight.core.parser import parse_tasks
from celery_inflight.fix.verify import why_not_fixable

sys.path.insert(0, str(Path(__file__).parent.parent / "evals"))
from cases import CASES  # noqa: E402


@pytest.mark.parametrize(("name", "old", "new"), CASES)
def test_every_eval_case_is_broken_and_fixable(name, old, new):
    [a], [b] = parse_tasks(old, "t.py", "t"), parse_tasks(new, "t.py", "t")
    assert why_not_fixable(a, b) is None
