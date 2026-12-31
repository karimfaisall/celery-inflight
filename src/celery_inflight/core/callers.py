"""Find the code that queues a task today, and see whether those exact calls would break."""

from __future__ import annotations

import ast
from collections.abc import Sequence
from dataclasses import dataclass, replace

from .jobs import POSITIONAL, JobShape, failure_of
from .models import Issue, Severity, Task
from .parser import last_name
from .rules import ARGS_SHIFTED

_DIRECT = {"delay", "delay_on_commit", "si"}
_WITH_OPTIONS = {"apply_async", "apply_async_on_commit"}
_SENDERS = _DIRECT | _WITH_OPTIONS | {"s", "signature"}
_BY_NAME = {"send_task", "signature"}


@dataclass(frozen=True)
class Caller:
    path: str
    line: int
    job: JobShape | None  # None when the arguments can't be read from the source, like *args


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
            found, shape = _scheduled(node, names, task)
        elif isinstance(node, ast.Call):
            found, shape = _sent(node, names, task)
        else:
            continue
        if found:
            out.append(Caller(path, node.lineno, shape))
    return out


def _local_names(tree: ast.Module, task: Task) -> set[str]:
    """What this file calls the task: its own names, plus any ``import job as other``."""
    own = {task.func_name, *task.instances}
    imports = (a for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names)
    return own | {a.asname for a in imports if a.asname and a.name in own}


def _sent(node: ast.Call, names: set[str], task: Task) -> tuple[bool, JobShape | None]:
    """Does this call queue the task, and with which arguments?"""
    func = node.func
    method = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", None)
    if method in _BY_NAME and _names_task(_argument(node, 0, "name", "task"), names, task):
        # A signature can still gain arguments from a chain, so only send_task is certain.
        return True, _options_shape(node, 1, task) if method == "send_task" else None
    if not isinstance(func, ast.Attribute) or method not in _SENDERS:
        return False, None
    target = func.value
    if isinstance(target, ast.Subscript):  # app.tasks["app.tasks.job"].delay()
        if not _names_task(target.slice, names, task):
            return False, None
    else:
        if task.is_class and isinstance(target, ast.Call):  # Job().delay()
            target = target.func
        if last_name(target) not in names:
            return False, None
    if method in _DIRECT:
        return True, _shape(node.args, [k.arg for k in node.keywords], task)
    if method in _WITH_OPTIONS:
        return True, _options_shape(node, 0, task)
    return True, None  # .s() and .signature() may receive an extra argument from a chain


def _scheduled(node: ast.Dict, names: set[str], task: Task) -> tuple[bool, JobShape | None]:
    """A beat schedule entry: ``{"task": "app.tasks.job", "schedule": 60, "args": (1,)}``."""
    entry = {k.value: v for k, v in zip(node.keys, node.values, strict=True) if isinstance(k, ast.Constant)}
    if "schedule" not in entry or not _names_task(entry.get("task"), names, task):
        return False, None
    if None in node.keys:  # a ** spread may add arguments
        return True, None
    return True, _literal_shape(entry.get("args"), entry.get("kwargs"), task)


def _names_task(node: ast.expr | None, names: set[str], task: Task) -> bool:
    """Is this the task's name, written out or as ``job.name``?"""
    if isinstance(node, ast.Attribute) and node.attr == "name":
        return last_name(node.value) in names
    return isinstance(node, ast.Constant) and node.value == task.name


def _argument(node: ast.Call, position: int, *keywords: str) -> ast.expr | None:
    if len(node.args) > position:
        return node.args[position]
    return next((k.value for k in node.keywords if k.arg in keywords), None)


def _options_shape(node: ast.Call, first: int, task: Task) -> JobShape | None:
    """Read ``args`` and ``kwargs`` from an apply_async-style call, where ``args`` is argument ``first``."""
    if any(k.arg is None for k in node.keywords) or any(isinstance(a, ast.Starred) for a in node.args):
        return None
    return _literal_shape(_argument(node, first, "args"), _argument(node, first + 1, "kwargs"), task)


def _literal_shape(args: ast.expr | None, kwargs: ast.expr | None, task: Task) -> JobShape | None:
    args = ast.Tuple([], ast.Load()) if _is_empty(args) else args
    kwargs = ast.Dict([], []) if _is_empty(kwargs) else kwargs
    if not isinstance(args, (ast.Tuple, ast.List)) or not isinstance(kwargs, ast.Dict):
        return None
    keywords = [k.value if isinstance(k, ast.Constant) and isinstance(k.value, str) else None for k in kwargs.keys]
    return _shape(args.elts, keywords, task)


def _is_empty(node: ast.expr | None) -> bool:
    return node is None or (isinstance(node, ast.Constant) and node.value is None)


def _shape(args: Sequence[ast.expr], keywords: Sequence[str | None], task: Task) -> JobShape | None:
    if None in keywords or any(isinstance(a, ast.Starred) for a in args):
        return None
    slots = [p.name for p in task.signature.parameters.values() if p.kind in POSITIONAL]
    if len(args) > len(slots):
        return None
    return JobShape(tuple(slots[: len(args)]), tuple(k for k in keywords if k))


def weigh(issue: Issue, callers: list[Caller], now: Task) -> Issue:
    """Attach the call sites that prove an error. Lower it only when every caller is known to be safe."""
    breaking = [c for c in callers if c.job and failure_of(c.job, now.signature)]
    if issue.rule == ARGS_SHIFTED.id:  # positions don't matter to callers that only use keywords
        breaking = [c for c in breaking if c.job and c.job.args]
    if breaking:
        return replace(issue, callers=tuple(f"{c.path}:{c.line}" for c in breaking))
    if not callers:  # finding nothing isn't proof: the caller may be in another repo or built at runtime
        return replace(issue, message=f"{issue.message} No caller found in this repo, so check by hand.")
    if all(c.job for c in callers):
        why = "None of the callers in this repo sends such a job."
        return replace(issue, severity=Severity.WARNING, message=f"{issue.message} {why}")
    return issue  # some callers can't be read, so stay strict
