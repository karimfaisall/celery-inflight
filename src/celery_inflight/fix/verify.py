"""Decide whether a proposed function is safe. This is the part that makes the AI's answer usable.

The model's code is never executed. It is parsed, and its signature is tested against every
shape of job that old code and new callers can produce.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator

from ..core.compare import compare_signatures, guess_renames
from ..core.jobs import P, failures
from ..core.models import Severity, Task
from ..core.parser import DEFAULT_APP_NAMES, parse_tasks
from ..core.rules import ARGS_SHIFTED


def why_not_fixable(old: Task, new: Task) -> str | None:
    """Reasons no rewrite of this one function can help, or None if it's worth trying."""
    rules = {i.rule for i in compare_signatures(old, new) if i.severity is Severity.ERROR}
    if not rules:
        return "nothing to fix in this task's arguments"
    if ARGS_SHIFTED.id in rules:
        return (
            "old jobs and new callers use the same position for different values, so no single "
            "function can serve both. Restore the old order, or create a new task with a new name"
        )
    if new.is_class:
        return "it's a class-based task, and the fixer only supports functions"
    if new.node.col_offset:
        return "the task is nested inside another block, which the fixer doesn't support"
    return None


def verify(old: Task, new: Task, code: str) -> list[str]:
    """Everything wrong with a proposed function. An empty list means it's accepted."""
    try:
        body = ast.parse(code).body
    except (SyntaxError, ValueError) as exc:
        return [f"it isn't valid Python: {exc}"]
    if len(body) != 1 or not isinstance(body[0], type(new.node)):
        return ["it must be exactly one function of the same kind (def or async def), and nothing else"]
    node = body[0]
    assert isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    problems = []
    if node.name != new.func_name:
        problems.append(f"the function must still be called '{new.func_name}'")
    if [ast.dump(d) for d in node.decorator_list] != [ast.dump(d) for d in new.node.decorator_list]:
        problems.append("the decorators must not change")
    if problems:
        return problems

    # The decorator is unchanged, so reuse the real parser with whatever app name it uses.
    names = {n.id for d in node.decorator_list for n in ast.walk(d) if isinstance(n, ast.Name)}
    names |= {n.attr for d in node.decorator_list for n in ast.walk(d) if isinstance(n, ast.Attribute)}
    prefix = "".join(f"from celery import shared_task as {n}\n" for n in sorted(names))
    tasks = parse_tasks(prefix + code, new.path, "m", DEFAULT_APP_NAMES | names)
    if len(tasks) != 1:
        return ["it is no longer recognised as a Celery task"]
    fixed = tasks[0]

    renames = guess_renames(old.signature, new.signature)
    for sender, who, mapping in ((old, "a queued job", renames), (new, "a new caller", {})):
        for failure in failures(sender.signature, fixed.signature, mapping)[:1]:
            call = failure.job.render(new.func_name)
            problems.append(f"{who} sending {call} still fails: {failure.detail}")
    lost = _calls(new.node) - _calls(node)
    if lost:
        problems.append(f"it no longer calls {', '.join(sorted(lost))}")
    partner = renames | {y: x for x, y in renames.items()}
    for p in fixed.signature.parameters.values():
        was = new.signature.parameters.get(p.name)
        if was is not None and was.default is not P.empty or repr(p.default) != "None":
            continue
        # For a renamed argument, checking either name is enough: every job carries one of them.
        if not any(_handles_none(node, n) for n in (p.name, partner.get(p.name)) if n):
            problems.append(f"'{p.name}' can now be None, but the body never checks for that")
    return problems


def _calls(node: ast.AST) -> set[str]:
    return {ast.unparse(n.func) for n in ast.walk(node) if isinstance(n, ast.Call)}


def _tests(node: ast.AST) -> Iterator[ast.expr]:
    for n in ast.walk(node):
        if isinstance(n, (ast.If, ast.IfExp, ast.While, ast.Assert)):
            yield n.test
        elif isinstance(n, ast.BoolOp):
            yield n
        elif isinstance(n, ast.Compare):
            yield n
        elif isinstance(n, ast.Match):
            yield n.subject


def _handles_none(node: ast.AST, name: str) -> bool:
    return any(isinstance(x, ast.Name) and x.id == name for t in _tests(node) for x in ast.walk(t))
