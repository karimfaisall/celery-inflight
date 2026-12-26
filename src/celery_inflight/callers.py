"""Find the code that queues a task today, and see whether those exact calls would break."""

from __future__ import annotations

import ast
import re
from collections.abc import Sequence
from dataclasses import dataclass, replace

from .calls import Call as Shape
from .calls import P, call_failure
from .git import Repo
from .models import Issue, Severity, Task

TEST_FILE = re.compile(r"(^|/)(tests?|testing)/|(^|/)(test_[^/]*|[^/]*_test|conftest)\.py$")
_SENDERS = {"delay", "apply_async", "s", "si", "signature"}
_BY_NAME = {"send_task", "signature"}
_NAME_RULES = {"task-renamed", "task-removed"}


@dataclass(frozen=True)
class Caller:
    path: str
    line: int
    shape: Shape | None  # None when the arguments can't be read from the source, like *args


def find_callers(source: str, path: str, task: Task) -> list[Caller]:
    """Every place in ``source`` that queues ``task``: by function, by task name, or from a beat schedule."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError):
        return []
    names = _local_names(tree, task)
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            found, shape = _scheduled(node, task)
        elif isinstance(node, ast.Call):
            found, shape = _sent(node, names, task)
        else:
            continue
        if found:
            out.append(Caller(path, node.lineno, shape))
    return out


def _local_names(tree: ast.Module, task: Task) -> set[str]:
    """What this file calls the task: its own name, plus any ``import job as other``."""
    imports = (a for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names)
    return {task.func_name} | {a.asname for a in imports if a.asname and a.name == task.func_name}


def _sent(node: ast.Call, names: set[str], task: Task) -> tuple[bool, Shape | None]:
    """Does this call queue the task, and with which arguments?"""
    func = node.func
    method = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", None)
    if method in _BY_NAME and _names_task(_argument(node, 0, "name", "task"), task):
        # A signature can still gain arguments from a chain, so only send_task is certain.
        return True, _options_shape(node, 1, task) if method == "send_task" else None
    if not isinstance(func, ast.Attribute) or method not in _SENDERS:
        return False, None
    target = func.value
    if (target.id if isinstance(target, ast.Name) else getattr(target, "attr", None)) not in names:
        return False, None
    if method in ("delay", "si"):
        return True, _shape(node.args, [k.arg for k in node.keywords], task)
    if method == "apply_async":
        return True, _options_shape(node, 0, task)
    return True, None  # .s() and .signature() may receive an extra argument from a chain


def _scheduled(node: ast.Dict, task: Task) -> tuple[bool, Shape | None]:
    """A beat schedule entry: ``{"task": "app.tasks.job", "schedule": 60, "args": (1,)}``."""
    entry = {k.value: v for k, v in zip(node.keys, node.values, strict=True) if isinstance(k, ast.Constant)}
    if "schedule" not in entry or not _names_task(entry.get("task"), task):
        return False, None
    if None in node.keys:  # a ** spread may add arguments
        return True, None
    return True, _literal_shape(entry.get("args"), entry.get("kwargs"), task)


def _names_task(node: ast.expr | None, task: Task) -> bool:
    return isinstance(node, ast.Constant) and node.value == task.name


def _argument(node: ast.Call, position: int, *keywords: str) -> ast.expr | None:
    if len(node.args) > position:
        return node.args[position]
    return next((k.value for k in node.keywords if k.arg in keywords), None)


def _options_shape(node: ast.Call, first: int, task: Task) -> Shape | None:
    """Read ``args`` and ``kwargs`` from an apply_async-style call, where ``args`` is argument ``first``."""
    if any(k.arg is None for k in node.keywords) or any(isinstance(a, ast.Starred) for a in node.args):
        return None
    return _literal_shape(_argument(node, first, "args"), _argument(node, first + 1, "kwargs"), task)


def _literal_shape(args: ast.expr | None, kwargs: ast.expr | None, task: Task) -> Shape | None:
    args = ast.Tuple([], ast.Load()) if _is_empty(args) else args
    kwargs = ast.Dict([], []) if _is_empty(kwargs) else kwargs
    if not isinstance(args, (ast.Tuple, ast.List)) or not isinstance(kwargs, ast.Dict):
        return None
    keywords = [k.value if isinstance(k, ast.Constant) and isinstance(k.value, str) else None for k in kwargs.keys]
    return _shape(args.elts, keywords, task)


def _is_empty(node: ast.expr | None) -> bool:
    return node is None or (isinstance(node, ast.Constant) and node.value is None)


def _shape(args: Sequence[ast.expr], keywords: Sequence[str | None], task: Task) -> Shape | None:
    if None in keywords or any(isinstance(a, ast.Starred) for a in args):
        return None
    slots = [
        p.name for p in task.signature.parameters.values() if p.kind in (P.POSITIONAL_ONLY, P.POSITIONAL_OR_KEYWORD)
    ]
    if len(args) > len(slots):
        return None
    return Shape(tuple(slots[: len(args)]), tuple(k for k in keywords if k))


def add_evidence(issues: list[Issue], old: list[Task], new: list[Task], repo: Repo, base: str) -> list[Issue]:
    """Attach real call sites to errors, and downgrade errors only when every caller is known to be safe."""
    before, after = {t.name: t for t in old}, {t.name: t for t in new}
    cache: dict[str, list[Caller]] = {}
    out = []
    for issue in issues:
        task, now = before.get(issue.task), after.get(issue.task)
        if issue.severity is not Severity.ERROR or issue.rule in _NAME_RULES or not task or not now:
            out.append(issue)
            continue
        if task.name not in cache:
            files = repo.files_containing(base, task.func_name, task.name)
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
        elif callers and all(c.shape for c in callers):
            why = "None of the callers in this repo sends such a job."
            out.append(replace(issue, severity=Severity.WARNING, message=f"{issue.message} {why}"))
        elif callers:
            out.append(issue)  # some callers can't be read, so stay strict
        else:  # finding nothing isn't proof: the caller may be in another repo or built at runtime
            out.append(replace(issue, message=f"{issue.message} No caller found in this repo, so check by hand."))
    return out
