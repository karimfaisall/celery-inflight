from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass, field

from .callers import TEST_FILE, add_evidence
from .compare import compare, order
from .git import Repo
from .models import Issue, Severity, Task
from .parser import DEFAULT_APP_NAMES, MAYBE_TASK, module_name, parse_tasks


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
    report.issues = order(add_evidence(compare(report.old, report.new), report.old, report.new, repo, base))
    return report
