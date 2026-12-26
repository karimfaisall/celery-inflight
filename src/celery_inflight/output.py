from __future__ import annotations

import json

from .check import Report
from .core.models import Issue, Severity


def _count(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def summary(report: Report) -> str:
    if not report.issues:
        return f"No problems found ({_count(report.checked, 'task')} in changed files)."
    errors = len(report.errors)
    return f"{_count(errors, 'error')}, {_count(len(report.issues) - errors, 'warning')}."


def _callers(issue: Issue) -> str:
    more = len(issue.callers) - 3
    return ", ".join(issue.callers[:3]) + (f" and {more} more" if more > 0 else "")


def _problem(issue: Issue) -> str:
    return issue.message + (f" Queued today by: {_callers(issue)}." if issue.callers else "")


def _line(issue: Issue) -> str:
    return f"{_problem(issue)} Fix: {issue.fix}"


def text(report: Report) -> str:
    out = []
    for i in report.issues:
        out += [f"{i.path}:{i.line}  {i.severity.value.upper()}  {i.rule}  {i.task}", f"  {i.message}"]
        if i.example:
            out.append(f"  Example: {i.example}")
        if i.callers:
            out.append(f"  Queued today by: {_callers(i)}")
        out += [f"  Fix: {i.fix}", ""]
    out += [f"Skipped {p}: can't be parsed" for p in report.skipped]
    out.append(summary(report))
    return "\n".join(out)


def as_json(report: Report) -> str:
    return json.dumps(
        {
            "checked": report.checked,
            "skipped": report.skipped,
            "issues": [i.as_dict() for i in report.issues],
        },
        indent=2,
    )


def _escape(value: str, prop: bool = False) -> str:
    value = value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    return value.replace(":", "%3A").replace(",", "%2C") if prop else value


def github(report: Report) -> str:
    """Workflow commands that GitHub shows as annotations on the changed lines."""

    def line(i: Issue) -> str:
        level = "error" if i.severity is Severity.ERROR else "warning"
        where = f"file={_escape(i.path, True)},line={i.line},title={_escape(i.rule, True)}"
        return f"::{level} {where}::{_escape(_line(i))}"

    return "\n".join([line(i) for i in report.issues] + [summary(report)])


def markdown(report: Report) -> str:
    out = ["## Celery queue safety", "", summary(report)]
    if report.issues:
        out += ["", "| | Task | Problem | Fix |", "|---|---|---|---|"]
        for i in report.issues:
            icon = "🔴" if i.severity is Severity.ERROR else "🟡"
            cells = (f"{icon} {i.rule}", f"`{i.task}`", _problem(i), i.fix)
            out.append("| " + " | ".join(c.replace("|", "\\|").replace("\n", " ") for c in cells) + " |")
    return "\n".join(out)


FORMATS = {"text": text, "json": as_json, "github": github, "markdown": markdown}
