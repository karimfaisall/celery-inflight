"""Every rule the tool can report: its name, level, explanation and advice, in one place."""

from __future__ import annotations

from dataclasses import dataclass

from .models import Issue, Severity, Task


@dataclass(frozen=True)
class Rule:
    id: str
    severity: Severity
    message: str  # may use {name}, {new_name} and {detail}
    fix: str

    def issue(
        self,
        task: Task,
        *,
        example: str | None = None,
        message: str = "",
        severity: Severity | None = None,
        **values: str,
    ) -> Issue:
        """Report this rule for ``task``. ``message`` and ``severity`` replace the usual ones."""
        return Issue(
            rule=self.id,
            severity=severity or self.severity,
            task=task.name,
            path=task.path,
            line=task.line,
            message=(message or self.message).format(**values),
            fix=self.fix.format(**values),
            example=example,
        )


NEW_REQUIRED_ARG = Rule(
    "new-required-arg",
    Severity.ERROR,
    "'{name}' is a new required argument. Queued jobs don't have it and will crash.",
    "Give '{name}' a default and handle it. Make it required in a later deploy.",
)
BECAME_REQUIRED = Rule(
    "became-required",
    Severity.ERROR,
    "'{name}' lost its default. Queued jobs that left it out will crash.",
    "Keep the default for '{name}' until old jobs are gone.",
)
ARG_REMOVED = Rule(
    "arg-removed",
    Severity.ERROR,
    "'{name}' was removed. Queued jobs that still pass it will crash.",
    "Stop sending '{name}' first, but keep accepting it. Remove it in a later deploy.",
)
ARG_RENAMED = Rule(
    "arg-renamed",
    Severity.ERROR,
    "'{name}' was replaced by '{new_name}'. Queued jobs that pass {name}=... will crash, and "
    "jobs that pass it by position will put the old value into '{new_name}'.",
    "Accept both names for one deploy, then drop '{name}'.",
)
ARGS_SHIFTED = Rule(
    "args-shifted",
    Severity.ERROR,
    "Argument positions changed. Queued jobs run without an error but with wrong data: {detail}.",
    "Restore the old order and add new arguments at the end, or create a new task with a new name.",
)
ARG_KEYWORD_ONLY = Rule(
    "arg-keyword-only",
    Severity.ERROR,
    "'{name}' is now keyword-only. Queued jobs that pass it by position will crash.",
    "Send '{name}' by keyword first. Make it keyword-only in a later deploy.",
)
TASK_RENAMED = Rule(
    "task-renamed",
    Severity.ERROR,
    "The task's name changed from '{name}' to '{new_name}'. Workers throw away queued jobs that use the old name.",
    'Keep the old name: add name="{name}" to the task decorator.',
)
TASK_REMOVED = Rule(
    "task-removed",
    Severity.WARNING,
    "Task '{name}' is gone. Workers throw away queued jobs for tasks they don't know.",
    "Deploy once with nothing calling the task, wait for the queue to empty, then delete it.",
)
NEW_OPTIONAL_ARG = Rule(
    "new-optional-arg",
    Severity.WARNING,
    "'{name}' is new. During the deploy, workers still on the old code crash if they get it.",
    "Fine if nothing sends '{name}' yet. Otherwise update workers first, then the code that sends it.",
)
BECAME_OPTIONAL = Rule(
    "became-optional",
    Severity.WARNING,
    "'{name}' is now optional. Workers still on the old code crash if it's left out.",
    "Keep sending '{name}' until every worker runs the new code.",
)
VARARGS_REMOVED = Rule(
    "varargs-removed",
    Severity.WARNING,
    "'{name}' was removed. Queued jobs that carry extra arguments will crash.",
    "Keep '{name}' for one more deploy, until old jobs are gone.",
)
ROLLING_DEPLOY = Rule(
    "rolling-deploy",
    Severity.WARNING,
    "Workers still on the old code can't handle some new calls: {detail}.",
    "Update workers first, then the code that sends the jobs.",
)

RULES = (
    NEW_REQUIRED_ARG,
    BECAME_REQUIRED,
    ARG_REMOVED,
    ARG_RENAMED,
    ARGS_SHIFTED,
    ARG_KEYWORD_ONLY,
    TASK_RENAMED,
    TASK_REMOVED,
    NEW_OPTIONAL_ARG,
    BECAME_OPTIONAL,
    VARARGS_REMOVED,
    ROLLING_DEPLOY,
)
