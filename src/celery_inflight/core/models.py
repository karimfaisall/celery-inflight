from __future__ import annotations

import ast
import inspect
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class Severity(str, Enum):
    ERROR = "error"  # jobs already in the queue are lost, crash, or run with wrong data
    WARNING = "warning"  # only unsafe while old and new code run side by side, or may be intended


@dataclass(frozen=True)
class Task:
    """A Celery task as declared in source code. Nothing is imported or executed."""

    name: str
    func_name: str  # or the class name, for a class-based task
    path: str
    line: int
    signature: inspect.Signature
    node: ast.FunctionDef | ast.AsyncFunctionDef = field(repr=False, compare=False)  # ``run`` for a class
    explicit_name: bool = False
    dynamic_name: bool = False
    wrappers: tuple[str, ...] = ()  # other decorators, which may change what the task accepts
    ignored: frozenset[str] = frozenset()  # rules silenced by a comment; "*" means all

    is_class: bool = False
    instances: tuple[str, ...] = ()  # variables that hold the registered object of a class-based task

    @property
    def sender(self) -> str:
        """What code calls ``.delay()`` on."""
        if self.instances:
            return self.instances[0]
        return f"{self.func_name}()" if self.is_class else self.func_name

    @property
    def body_key(self) -> str:
        return "\n".join(ast.dump(s) for s in self.node.body)


@dataclass(frozen=True)
class Issue:
    rule: str
    severity: Severity
    task: str
    path: str
    line: int
    message: str
    fix: str
    example: str | None = None
    callers: tuple[str, ...] = ()  # "path:line" of code that queues such a job today

    def as_dict(self) -> dict[str, Any]:
        return {
            "rule": self.rule,
            "severity": self.severity.value,
            "task": self.task,
            "path": self.path,
            "line": self.line,
            "message": self.message,
            "fix": self.fix,
            "example": self.example,
            "callers": list(self.callers),
        }
