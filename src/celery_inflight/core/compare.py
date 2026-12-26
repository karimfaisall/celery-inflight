"""Turn two sets of tasks into a list of issues."""

from __future__ import annotations

import difflib
import inspect
from collections.abc import Iterable, Mapping
from dataclasses import replace
from enum import Enum, auto

from . import rules
from .jobs import POSITIONAL, VARIADIC, Failure, P, failures
from .models import Issue, Severity, Task

_SIMILAR = 0.75


class Cause(Enum):
    """Why one job can't be handled, before deciding what that means for the person reading."""

    MISSING = auto()  # the receiver needs an argument the sender has never heard of
    LEFT_OUT = auto()  # the receiver needs an argument the sender may omit
    RENAMED = auto()
    UNKNOWN = auto()  # the job carries an argument the receiver doesn't have
    KEYWORD_ONLY = auto()
    SHIFTED = auto()


# Old code queued the job, new code runs it.
_QUEUED = {
    Cause.MISSING: rules.NEW_REQUIRED_ARG,
    Cause.LEFT_OUT: rules.BECAME_REQUIRED,
    Cause.RENAMED: rules.ARG_RENAMED,
    Cause.UNKNOWN: rules.ARG_REMOVED,
    Cause.KEYWORD_ONLY: rules.ARG_KEYWORD_ONLY,
    Cause.SHIFTED: rules.ARGS_SHIFTED,
}
# New code queued the job, a worker still on the old code runs it. Anything else is ROLLING_DEPLOY.
_ROLLING = {
    Cause.UNKNOWN: rules.NEW_OPTIONAL_ARG,
    Cause.LEFT_OUT: rules.BECAME_OPTIONAL,
    Cause.MISSING: rules.BECAME_OPTIONAL,
}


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
                issues.append(rules.TASK_REMOVED.issue(task, name=task.name))
            continue
        added.remove(match)
        pairs.append((task, match))
        if not task.dynamic_name and not match.dynamic_name:
            renamed = rules.TASK_RENAMED.issue(match, name=task.name, new_name=match.name)
            issues.append(replace(renamed, task=task.name))

    for a, b in pairs:
        issues += compare_signatures(a, b)

    ignored = {(t.path, t.line): t.ignored for t in after.values()}

    def is_ignored(issue: Issue) -> bool:
        # A removed task has no code left to put a comment on.
        silenced = ignored.get((issue.path, issue.line), frozenset())
        return issue.rule != rules.TASK_REMOVED.id and not silenced.isdisjoint({"*", issue.rule})

    return order([i for i in issues if not is_ignored(i)])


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


def guess_renames(old: inspect.Signature, new: inspect.Signature) -> dict[str, str]:
    """Pair up parameters that swapped name but kept their position."""
    a = [p.name for p in old.parameters.values() if p.kind in POSITIONAL]
    b = [p.name for p in new.parameters.values() if p.kind in POSITIONAL]
    return {x: y for x, y in zip(a, b, strict=False) if x not in new.parameters and y not in old.parameters}


def compare_signatures(old: Task, new: Task) -> list[Issue]:
    a, b = old.signature, new.signature
    renames = guess_renames(a, b)
    causes: dict[tuple[Cause, str], Failure] = {}
    for failure in failures(a, b, renames):
        for key in _causes(failure, a, b, renames):
            known = causes.get(key)
            # Silent wrong data is worse than a crash, so prefer it as the example.
            if known is None or (known.kind == "crash" and failure.kind == "wrong-data"):
                causes[key] = failure
    issues = [_queued_issue(cause, p, f, old, new, renames) for (cause, p), f in causes.items()]

    for kind, label in ((P.VAR_POSITIONAL, "*args"), (P.VAR_KEYWORD, "**kwargs")):
        if _has(a, kind) and not _has(b, kind):
            issues.append(rules.VARARGS_REMOVED.issue(new, name=label))

    # Then the other direction: during a rolling deploy, new code sends jobs to old workers.
    covered = {p for _, p in causes} | set(renames.values())
    shifted = any(cause is Cause.SHIFTED for cause, _ in causes)
    backwards = {y: x for x, y in renames.items()}
    rolling: dict[tuple[Cause, str], Failure] = {}
    for failure in failures(b, a, backwards):
        for cause, p in _causes(failure, b, a, backwards):
            if p not in covered and not (cause is Cause.SHIFTED and shifted):
                rolling.setdefault((cause, p), failure)
    for (cause, p), failure in rolling.items():
        rule = _ROLLING.get(cause, rules.ROLLING_DEPLOY)
        issues.append(rule.issue(new, example=failure.job.render(new.func_name), name=p, detail=failure.detail))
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
) -> list[tuple[Cause, str]]:
    """Explain one failing call as (cause, parameter) pairs."""
    if failure.kind == "wrong-data":
        return [(Cause.SHIFTED, "")]
    job = failure.job
    slots = [p.name for p in receiver.parameters.values() if p.kind in POSITIONAL]
    filled = set(slots[: len(job.args)]) | set(job.kwargs)
    causes: list[tuple[Cause, str]] = []
    for p in receiver.parameters.values():
        if p.kind in VARIADIC or p.default is not P.empty or p.name in filled:
            continue
        if p.name in job.passed:
            if p.kind is not P.KEYWORD_ONLY:  # reported below as "keyword-only"
                causes.append((Cause.SHIFTED, ""))
        elif p.name in sender.parameters:
            causes.append((Cause.LEFT_OUT, p.name))
        elif p.name not in renames.values():
            causes.append((Cause.MISSING, p.name))
    if not _has(receiver, P.VAR_KEYWORD):
        for name in job.kwargs:
            if name not in receiver.parameters:
                causes.append((Cause.RENAMED if name in renames else Cause.UNKNOWN, name))
    if len(job.args) > len(slots) and not _has(receiver, P.VAR_POSITIONAL):
        for name in job.args:
            if name not in receiver.parameters and name not in renames:
                causes.append((Cause.UNKNOWN, name))
            elif name in receiver.parameters and receiver.parameters[name].kind is P.KEYWORD_ONLY:
                causes.append((Cause.KEYWORD_ONLY, name))
    return list(dict.fromkeys(causes)) or [(Cause.SHIFTED, "")]


def _queued_issue(cause: Cause, name: str, failure: Failure, old: Task, new: Task, renames: Mapping[str, str]) -> Issue:
    message, severity = "", None
    if cause is Cause.MISSING and _has(old.signature, P.VAR_KEYWORD):
        severity = Severity.WARNING
        message = "'{name}' is now required. Queued jobs crash unless they already sent it via **kwargs."
    elif cause is Cause.SHIFTED and failure.kind == "crash":
        message = "Argument positions changed. Queued jobs that pass values by position will crash."
    return _QUEUED[cause].issue(
        new,
        example=failure.job.render(old.func_name),
        message=message,
        severity=severity,
        name=name,
        new_name=renames.get(name, ""),
        detail=failure.detail,
    )
