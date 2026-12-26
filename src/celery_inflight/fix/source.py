"""Read and replace one task inside a file, leaving every other line alone."""

from __future__ import annotations

from ..core.models import Task


def source_of(text: str, task: Task) -> str:
    start, end = span(task)
    return "\n".join(text.splitlines()[start - 1 : end])


def span(task: Task) -> tuple[int, int]:
    start = min([task.node.lineno, *(d.lineno for d in task.node.decorator_list)])
    return start, task.node.end_lineno or task.node.lineno


def splice(text: str, task: Task, code: str) -> str:
    """Replace the task's source in a file and leave every other line alone."""
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines(keepends=True)
    start, end = span(task)
    tail = newline if lines[end - 1].endswith(("\n", "\r")) else ""
    lines[start - 1 : end] = [newline.join(code.splitlines()) + tail]
    return "".join(lines)
