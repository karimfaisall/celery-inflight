"""Work out which calls stop working between two signatures by actually binding them.

A queued job is just ``(args, kwargs)`` that was valid for the old signature. So we build the
different shapes such a job can have, bind each to the new signature, and see whether it is
rejected, or accepted with a value landing in the wrong parameter.
"""

from __future__ import annotations

import inspect
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Literal

P = inspect.Parameter
POSITIONAL = (P.POSITIONAL_ONLY, P.POSITIONAL_OR_KEYWORD)
VARIADIC = (P.VAR_POSITIONAL, P.VAR_KEYWORD)


@dataclass(frozen=True)
class JobShape:
    """The arguments one queued job carries."""

    args: tuple[str, ...]  # each value is the name of the parameter it was meant for
    kwargs: tuple[str, ...]

    @property
    def passed(self) -> frozenset[str]:
        return frozenset(self.args + self.kwargs)

    def render(self, func: str) -> str:
        parts = [f"<{a}>" for a in self.args] + [f"{k}=<{k}>" for k in self.kwargs]
        return f"{func}.delay({', '.join(parts)})"


@dataclass(frozen=True)
class Failure:
    job: JobShape
    kind: Literal["crash", "wrong-data"]
    detail: str
    wrong: tuple[tuple[str, str], ...] = ()  # (meant for, landed in)


def job_shapes(sig: inspect.Signature) -> Iterator[JobShape]:
    """Every useful shape of valid call: each positional/keyword split, with optional
    parameters all left out, all passed, passed one at a time, or omitted one at a time."""
    params = [p for p in sig.parameters.values() if p.kind not in VARIADIC]
    positional = [p for p in params if p.kind in POSITIONAL]
    required = {p.name for p in params if p.default is P.empty}
    optional = [p.name for p in params if p.default is not P.empty]
    choices = {frozenset(), frozenset(optional)}
    choices |= {frozenset({o}) for o in optional}
    choices |= {frozenset(optional) - {o} for o in optional}
    seen: set[JobShape] = set()
    for chosen in sorted(choices, key=lambda c: (len(c), sorted(c))):
        use = required | chosen
        # Prefer the most positional form first: it is how most people write .delay()
        for split in range(len(positional), -1, -1):
            head = positional[:split]
            if any(p.name not in use for p in head):
                continue
            rest = [p for p in params if p.name in use and p not in head]
            if any(p.kind is P.POSITIONAL_ONLY for p in rest):
                continue
            job = JobShape(tuple(p.name for p in head), tuple(p.name for p in rest))
            if job not in seen:
                seen.add(job)
                yield job


def failures(
    sender: inspect.Signature,
    receiver: inspect.Signature,
    renames: Mapping[str, str] | None = None,
) -> list[Failure]:
    """Calls valid for ``sender`` that ``receiver`` rejects or misreads.

    ``renames`` maps sender names to receiver names that mean the same thing.
    """
    results = (failure_of(job, receiver, renames) for job in job_shapes(sender))
    return [f for f in results if f]


def failure_of(job: JobShape, receiver: inspect.Signature, renames: Mapping[str, str] | None = None) -> Failure | None:
    """What goes wrong when ``receiver`` gets this job, or None if it's handled correctly."""
    renames = renames or {}
    try:
        bound = receiver.bind(*job.args, **{k: k for k in job.kwargs})
    except TypeError as exc:
        return Failure(job, "crash", str(exc))
    wrong = tuple(
        (value, name)
        for name, value in bound.arguments.items()
        if receiver.parameters[name].kind not in VARIADIC and value != name and renames.get(value) != name
    )
    if not wrong:
        return None
    detail = ", ".join(f"the value for '{a}' arrives as '{b}'" for a, b in wrong)
    return Failure(job, "wrong-data", detail, wrong)
