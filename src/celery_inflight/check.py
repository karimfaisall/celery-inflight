"""The whole check: read two versions from git, compare them, then look for real callers."""

from __future__ import annotations

import re
from collections.abc import Collection
from dataclasses import dataclass, field

from .core.callers import Caller, find_callers, weigh
from .core.compare import compare, order
from .core.models import Issue, Severity, Task
from .core.parser import DEFAULT_APP_NAMES, MAYBE_TASK, module_name, parse_tasks
from .core.rules import TASK_REMOVED, TASK_RENAMED
from .git import Repo

TEST_FILE = re.compile(r"(^|/)(tests?|testing)/|(^|/)(test_[^/]*|[^/]*_test|conftest)\.py$")


@dataclass
class Report:
    issues: list[Issue] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)  # files that couldn't be parsed
    checked: int = 0  # tasks compared
    old: list[Task] = field(default_factory=list, repr=False)
    new: list[Task] = field(default_factory=list, repr=False)

    @property
    def errors(self) -> list[Issue]:
        return [i for i in self.issues if i.severity is Severity.ERROR]


def check(
    repo: Repo,
    base: str,
    head: str | None = None,
    app_names: Collection[str] = DEFAULT_APP_NAMES,
    include_tests: bool = False,
    use_merge_base: bool = True,
) -> Report:
    """Compare ``base`` with ``head`` (or the working tree when ``head`` is None)."""
    base = repo.commit(base)
    head = repo.commit(head) if head else None
    if use_merge_base:
        base = repo.merge_base(base, head or "HEAD")
    paths = [p for p in repo.changed(base, head) if include_tests or not TEST_FILE.search(p)]
    texts = {p: (repo.read(base, p), repo.read(head, p)) for p in paths}
    # Most changes don't touch a task file at all, so skip the package listing for those.
    texts = {p: t for p, t in texts.items() if any(s and MAYBE_TASK.search(s) for s in t)}
    report = Report()
    if not texts:
        return report
    packages = (repo.package_dirs(base), repo.package_dirs(head))
    for path, versions in texts.items():
        parsed: list[list[Task]] = []
        try:
            for text, dirs in zip(versions, packages, strict=True):
                parsed.append(parse_tasks(text or "", path, module_name(path, dirs), app_names))
        except (SyntaxError, ValueError, RecursionError):
            report.skipped.append(path)
            continue
        report.old += parsed[0]
        report.new += parsed[1]
    report.checked = len({t.name for t in report.old})
    report.issues = order(_add_evidence(compare(report.old, report.new), report, repo, base))
    return report


def _add_evidence(issues: list[Issue], report: Report, repo: Repo, base: str) -> list[Issue]:
    """Back up each argument error with the code that queues such a job today."""
    before, after = {t.name: t for t in report.old}, {t.name: t for t in report.new}
    cache: dict[str, list[Caller]] = {}

    def callers(task: Task) -> list[Caller]:
        if task.name not in cache:
            words = (task.func_name, task.name, *task.instances)
            files = [f for f in repo.files_containing(base, *words) if not TEST_FILE.search(f)]
            cache[task.name] = [c for f in files for c in find_callers(repo.read(base, f) or "", f, task)]
        return cache[task.name]

    out = []
    for issue in issues:
        old, new = before.get(issue.task), after.get(issue.task)
        about_name = issue.rule in (TASK_RENAMED.id, TASK_REMOVED.id)  # lost whatever the arguments are
        if issue.severity is Severity.ERROR and not about_name and old and new:
            issue = weigh(issue, callers(old), new)
        out.append(issue)
    return out
