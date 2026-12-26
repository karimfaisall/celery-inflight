"""Turn two sets of tasks into a list of issues."""

from __future__ import annotations

import difflib
import inspect
from collections.abc import Iterable, Mapping
from dataclasses import replace

from .calls import Failure, P, failures
from .models import Issue, Severity, Task

_POSITIONAL = (P.POSITIONAL_ONLY, P.POSITIONAL_OR_KEYWORD)
_VARIADIC = (P.VAR_POSITIONAL, P.VAR_KEYWORD)
_SIMILAR = 0.75


def compare(old: Iterable[Task], new: Iterable[Task]) -> list[Issue]:
    """Issues caused by deploying ``new`` while jobs created by ``old`` still exist."""
    before = {t.name: t for t in old}
    after = {t.name: t for t in new}
    pairs = [(before[n], after[n]) for n in before.keys() & after.keys()]
    gone = [before[n] for n in sorted(before.keys() - after.keys())]
    added = [after[n] for n in sorted(after.keys() - before.keys())]
    issues: list[Issue] = []

    for task in gone:
        match = _find_successor(task, added)
        if match is None:
            if not task.dynamic_name:
                issues.append(_removed(task))
            continue
        added.remove(match)
        pairs.append((task, match))
        if not task.dynamic_name and not match.dynamic_name:
            issues.append(_renamed(task, match))

    for a, b in pairs:
        issues += compare_signatures(a, b)

    ignored = {(t.path, t.line): t.ignored for t in after.values()}
    issues = [
        i for i in issues if i.rule == "task-removed" or not {"*", i.rule} & ignored.get((i.path, i.line), frozenset())
    ]
    return order(issues)


def order(issues: list[Issue]) -> list[Issue]:
    return sorted(issues, key=lambda i: (i.severity is not Severity.ERROR, i.path, i.line, i.rule))


def _find_successor(task: Task, added: list[Task]) -> Task | None:
    same_name = [t for t in added if t.func_name == task.func_name]
    if len(same_name) == 1:
        return same_name[0]
    same_file = [t for t in same_name if t.path == task.path]
    if len(same_file) == 1:
        return same_file[0]
    scored = [
        (difflib.SequenceMatcher(None, task.body_key, t.body_key, autojunk=False).ratio(), t)
        for t in added
        if len(task.node.body) > 1 and (t.path == task.path or t.body_key == task.body_key)
    ]
    best = max(scored, key=lambda s: s[0], default=None)
    return best[1] if best and best[0] >= _SIMILAR else None


def _removed(task: Task) -> Issue:
    return Issue(
        "task-removed",
        Severity.WARNING,
        task.name,
        task.path,
        task.line,
        f"Task '{task.name}' is gone. Workers throw away queued jobs for tasks they don't know.",
        "Deploy once with nothing calling the task, wait for the queue to empty, then delete it.",
    )


def _renamed(old: Task, new: Task) -> Issue:
    return Issue(
        "task-renamed",
        Severity.ERROR,
        old.name,
        new.path,
        new.line,
        f"The task's name changed from '{old.name}' to '{new.name}'. "
        "Workers throw away queued jobs that use the old name.",
        f'Keep the old name: add name="{old.name}" to the task decorator.',
    )


def guess_renames(old: inspect.Signature, new: inspect.Signature) -> dict[str, str]:
    """Pair up parameters that swapped name but kept their position."""
    a = [p.name for p in old.parameters.values() if p.kind in _POSITIONAL]
    b = [p.name for p in new.parameters.values() if p.kind in _POSITIONAL]
    return {x: y for x, y in zip(a, b, strict=False) if x not in new.parameters and y not in old.parameters}


def compare_signatures(old: Task, new: Task) -> list[Issue]:
    a, b = old.signature, new.signature
    renames = guess_renames(a, b)
    causes: dict[tuple[str, str], Failure] = {}
    for failure in failures(a, b, renames):
        for cause in _causes(failure, a, b, renames):
            known = causes.get(cause)
            # Silent wrong data is worse than a crash, so prefer it as the example.
            if known is None or (known.kind == "crash" and failure.kind == "wrong-data"):
                causes[cause] = failure
    issues = [_queued_issue(rule, p, f, old, new, renames) for (rule, p), f in causes.items()]

    for kind, label in ((P.VAR_POSITIONAL, "*args"), (P.VAR_KEYWORD, "**kwargs")):
        if _has(a, kind) and not _has(b, kind):
            message = f"'{label}' was removed. Queued jobs that carry extra arguments will crash."
            fix = f"Keep '{label}' for one more deploy, until old jobs are gone."
            issues.append(_issue("varargs-removed", Severity.WARNING, new, message, fix))

    # Then the other direction: during a rolling deploy, new code sends jobs to old workers.
    covered = {p for _, p in causes} | set(renames.values())
    shifted = any(rule == "args-shifted" for rule, _ in causes)
    backwards = {y: x for x, y in renames.items()}
    rolling: dict[tuple[str, str], Failure] = {}
    for failure in failures(b, a, backwards):
        for rule, p in _causes(failure, b, a, backwards):
            if p not in covered and not (rule == "args-shifted" and shifted):
                rolling.setdefault((rule, p), failure)
    issues += [_rolling_issue(rule, p, f, old, new) for (rule, p), f in rolling.items()]
    if changed := sorted(set(old.wrappers) ^ set(new.wrappers)):
        # A wrapper can add or remove arguments, and we don't run code to find out.
        note = f" Not certain: the decorator @{changed[0]} was added or removed too, and may handle this."
        issues = [
            replace(i, severity=Severity.WARNING, message=i.message + note) if i.severity is Severity.ERROR else i
            for i in issues
        ]
    return issues


def _has(sig: inspect.Signature, kind: inspect._ParameterKind) -> bool:
    return any(p.kind is kind for p in sig.parameters.values())


def _causes(
    failure: Failure, sender: inspect.Signature, receiver: inspect.Signature, renames: Mapping[str, str]
) -> list[tuple[str, str]]:
    """Explain one failing call as (rule, parameter) pairs."""
    if failure.kind == "wrong-data":
        return [("args-shifted", "")]
    call = failure.call
    slots = [p.name for p in receiver.parameters.values() if p.kind in _POSITIONAL]
    filled = set(slots[: len(call.args)]) | set(call.kwargs)
    causes: list[tuple[str, str]] = []
    for p in receiver.parameters.values():
        if p.kind in _VARIADIC or p.default is not P.empty or p.name in filled:
            continue
        if p.name in call.passed:
            if p.kind is not P.KEYWORD_ONLY:  # reported below as "keyword-only"
                causes.append(("args-shifted", ""))
        elif p.name in sender.parameters:
            causes.append(("required", p.name))
        elif p.name not in renames.values():
            causes.append(("missing", p.name))
    if not _has(receiver, P.VAR_KEYWORD):
        for name in call.kwargs:
            if name not in receiver.parameters:
                causes.append(("renamed" if name in renames else "unknown", name))
    if len(call.args) > len(slots) and not _has(receiver, P.VAR_POSITIONAL):
        for name in call.args:
            if name not in receiver.parameters and name not in renames:
                causes.append(("unknown", name))
            elif name in receiver.parameters and receiver.parameters[name].kind is P.KEYWORD_ONLY:
                causes.append(("keyword-only", name))
    return list(dict.fromkeys(causes)) or [("args-shifted", "")]


def _issue(rule: str, severity: Severity, task: Task, message: str, fix: str, example: str | None = None) -> Issue:
    return Issue(rule, severity, task.name, task.path, task.line, message, fix, example)


def _queued_issue(cause: str, name: str, failure: Failure, old: Task, new: Task, renames: Mapping[str, str]) -> Issue:
    example = failure.call.render(old.func_name)
    severity = Severity.ERROR
    if cause == "missing":
        rule = "new-required-arg"
        message = f"'{name}' is a new required argument. Queued jobs don't have it and will crash."
        fix = f"Give '{name}' a default and handle it. Make it required in a later deploy."
        if _has(old.signature, P.VAR_KEYWORD):
            severity = Severity.WARNING
            message = f"'{name}' is now required. Queued jobs crash unless they already sent it via **kwargs."
    elif cause == "required":
        rule = "became-required"
        message = f"'{name}' lost its default. Queued jobs that left it out will crash."
        fix = f"Keep the default for '{name}' until old jobs are gone."
    elif cause == "renamed":
        rule = "arg-renamed"
        message = (
            f"'{name}' was replaced by '{renames[name]}'. Queued jobs that pass {name}=... will crash, and "
            f"jobs that pass it by position will put the old value into '{renames[name]}'."
        )
        fix = f"Accept both names for one deploy, then drop '{name}'."
    elif cause == "unknown":
        rule = "arg-removed"
        message = f"'{name}' was removed. Queued jobs that still pass it will crash."
        fix = f"Stop sending '{name}' first, but keep accepting it. Remove it in a later deploy."
    elif cause == "keyword-only":
        rule = "arg-keyword-only"
        message = f"'{name}' is now keyword-only. Queued jobs that pass it by position will crash."
        fix = f"Send '{name}' by keyword first. Make it keyword-only in a later deploy."
    else:
        rule = "args-shifted"
        if failure.kind == "wrong-data":
            message = (
                f"Argument positions changed. Queued jobs run without an error but with wrong data: {failure.detail}."
            )
        else:
            message = "Argument positions changed. Queued jobs that pass values by position will crash."
        fix = "Restore the old order and add new arguments at the end, or create a new task with a new name."
    return _issue(rule, severity, new, message, fix, example)


def _rolling_issue(cause: str, name: str, failure: Failure, old: Task, new: Task) -> Issue:
    example = failure.call.render(new.func_name)
    if cause == "unknown":
        rule = "new-optional-arg"
        message = f"'{name}' is new. During the deploy, workers still on the old code crash if they get it."
        fix = f"Fine if nothing sends '{name}' yet. Otherwise update workers first, then the code that sends it."
    elif cause in ("required", "missing"):
        rule = "became-optional"
        message = f"'{name}' is now optional. Workers still on the old code crash if it's left out."
        fix = f"Keep sending '{name}' until every worker runs the new code."
    else:
        rule = "rolling-deploy"
        message = f"Workers still on the old code can't handle some new calls: {failure.detail}."
        fix = "Update workers first, then the code that sends the jobs."
    return _issue(rule, Severity.WARNING, new, message, fix, example)
