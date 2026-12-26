"""Keep the promises the README and the design doc make about the code."""

import ast
import re
from pathlib import Path

import celery_inflight
from celery_inflight.core.rules import RULES

PACKAGE = Path(celery_inflight.__file__).parent
README = (Path(__file__).parent.parent / "README.md").read_text(encoding="utf-8")


def imports(file: Path) -> set[str]:
    out = set()
    for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            out |= {a.name.partition(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            out.add("." * node.level + (node.module or "").partition(".")[0])
    return out


def test_core_does_no_io_and_depends_on_nothing_outside_itself():
    for file in (PACKAGE / "core").glob("*.py"):
        used = imports(file)
        assert not [m for m in used if m.startswith("..")], file.name
        assert not used & {"subprocess", "os", "socket", "urllib", "celery", "anthropic"}, file.name


def test_checking_never_needs_the_ai_code():
    for name in ("check.py", "git.py", "output.py"):
        assert not {".fix", "anthropic"} & imports(PACKAGE / name), name


def test_every_rule_is_documented_with_its_level():
    documented = re.findall(r"^\| `([a-z-]+)` \|.*\| (error|warning) \|$", README, re.M)
    assert documented == [(r.id, r.severity.value) for r in RULES]
