"""Find the code that queues a task today, and see whether those exact calls would break."""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, replace

from .calls import Call as Shape
from .calls import P, call_failure
from .git import Repo
from .models import Issue, Severity, Task

TEST_FILE = re.compile(r"(^|/)(tests?|testing)/|(^|/)(test_[^/]*|[^/]*_test|conftest)\.py$")
_SENDERS = {"delay", "apply_async", "s", "si", "signature"}
_NAME_RULES = {"task-renamed", "task-removed"}


@dataclass(frozen=True)
class Caller:
    path: str
    line: int
    shape: Shape | None  # None when the arguments can't be read from the source, like *args


def find_callers(source: str, path: str, task: Task) -> list[Caller]:
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError):
        return []
    out = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            continue
        target = node.func.value
        name = target.id if isinstance(target, ast.Name) else getattr(target, "attr", None)
        if node.func.attr in _SENDERS and name == task.func_name:
            out.append(Caller(path, node.lineno, _shape(node, node.func.attr, task)))
    return out


def _shape(node: ast.Call, sender: str, task: Task) -> Shape | None:
    if sender in ("delay", "si"):
        args, keywords = node.args, [k.arg for k in node.keywords]
    elif sender == "apply_async":
        given = {k.arg: k.value for k in node.keywords}
        if None in given:
            return None
        given |= dict(zip(("args", "kwargs"), node.args, strict=False))
        a, k = given.get("args") or ast.Tuple([], ast.Load()), given.get("kwargs") or ast.Dict([], [])
        if not isinstance(a, (ast.Tuple, ast.List)) or not isinstance(k, ast.Dict):
            return None
        args = a.elts
        keywords = [x.value if isinstance(x, ast.Constant) and isinstance(x.value, str) else None for x in k.keys]
    else:
        return None  # .s() and .signature() may receive an extra argument from a chain
    if None in keywords or any(isinstance(x, ast.Starred) for x in args):
        return None
    slots = [
        p.name for p in task.signature.parameters.values() if p.kind in (P.POSITIONAL_ONLY, P.POSITIONAL_OR_KEYWORD)
    ]
    if len(args) > len(slots):
        return None
    return Shape(tuple(slots[: len(args)]), tuple(k for k in keywords if k))


def add_evidence(issues: list[Issue], old: list[Task], new: list[Task], repo: Repo, base: str) -> list[Issue]:
    """Attach real call sites to errors, and downgrade errors that none of them trigger."""
    before, after = {t.name: t for t in old}, {t.name: t for t in new}
    cache: dict[str, list[Caller]] = {}
    out = []
    for issue in issues:
        task, now = before.get(issue.task), after.get(issue.task)
        if issue.severity is not Severity.ERROR or issue.rule in _NAME_RULES or not task or not now:
            out.append(issue)
            continue
        if task.name not in cache:
            files = repo.files_containing(base, task.func_name)
            cache[task.name] = [
                c for f in files if not TEST_FILE.search(f) for c in find_callers(repo.read(base, f) or "", f, task)
            ]
        callers = cache[task.name]
        breaking = [c for c in callers if c.shape and call_failure(c.shape, now.signature)]
        if issue.rule == "args-shifted":  # positions don't matter to callers that only use keywords
            breaking = [c for c in breaking if c.shape and c.shape.args]
        if breaking:
            where = tuple(f"{c.path}:{c.line}" for c in breaking)
            out.append(replace(issue, callers=where))
        elif any(c.shape is None for c in callers):
            out.append(issue)  # can't tell, so stay strict
        else:
            why = "None of the callers in this repo sends such a job." if callers else "No caller found in this repo."
            out.append(replace(issue, severity=Severity.WARNING, message=f"{issue.message} {why}"))
    return out
