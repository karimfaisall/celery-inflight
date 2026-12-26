"""Run the fixer over every broken task in a report, then show or save the result."""

from __future__ import annotations

import difflib

from ..check import Report
from ..core.models import Task
from ..core.rules import TASK_RENAMED
from ..git import Repo
from .model import Anthropic, Model
from .propose import propose
from .source import splice
from .verify import why_not_fixable


def fix(repo: Repo, base: str, report: Report, only: str | None, model_name: str, write: bool) -> int:
    """Returns the exit code: 0 when every broken task has a verified fix, 1 otherwise."""
    renamed = [i for i in report.errors if i.rule == TASK_RENAMED.id]
    for issue in renamed:
        print(f"{issue.path}:{issue.line}  no AI needed. {issue.fix}")
    todo = _broken_tasks(report, only)
    if not todo:
        print("No broken task arguments to fix.")
        return int(bool(renamed))

    base = repo.merge_base(repo.commit(base), "HEAD")
    old = {t.name: t for t in report.old}
    model: Model | None = None
    failed = len(renamed)
    for task in todo:
        print(f"\n{task.path}:{task.line}  {task.name}")
        before = old.get(task.name)
        if before is None:
            print("  Restore the task's name first, then run this again.")
            failed += 1
        elif reason := why_not_fixable(before, task):
            print(f"  Can't fix this one: {reason}.")
            failed += 1
        else:
            if model is None:
                print(f"  Sending this task's old and new source to {model_name} (Anthropic).")
                model = Anthropic(model_name)
            failed += not _fix_one(repo, base, before, task, model, write)
    if model:
        print(f"\nTokens: {model.usage.input_tokens} in, {model.usage.output_tokens} out.")
    if not write:
        print("Nothing was changed. Add --write to save. Review the fallback values either way.")
    return int(bool(failed))


def _broken_tasks(report: Report, only: str | None) -> list[Task]:
    """Bottom of each file first, so earlier line numbers stay valid while writing."""
    broken = {i.task for i in report.errors if i.rule != TASK_RENAMED.id}
    wanted = (t for t in report.new if t.name in broken and only in (None, t.name, t.func_name))
    return sorted(wanted, key=lambda t: (t.path, -t.line))


def _fix_one(repo: Repo, base: str, old: Task, new: Task, model: Model, write: bool) -> bool:
    file = repo.root / new.path
    text = file.read_bytes().decode("utf-8")
    try:
        result = propose(old, new, repo.read(base, old.path) or "", text, model)
    except Exception as exc:  # network, auth and rate limit errors from the SDK
        raise RuntimeError(f"the model call failed: {exc}") from exc
    if result.code is None:
        print(f"  No safe version after {result.attempts} tries: {'; '.join(result.problems)}")
        return False
    fixed = splice(text, new, result.code)
    diff = difflib.unified_diff(text.splitlines(), fixed.splitlines(), new.path, new.path, lineterm="")
    print("\n".join(diff))
    print(f"\n  Verified against old jobs and new callers (try {result.attempts}). {result.note}")
    if write:
        file.write_bytes(fixed.encode("utf-8"))
        print("  Saved.")
    return True
