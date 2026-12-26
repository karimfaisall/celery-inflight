import inspect

import pytest
from helpers import HEADER, one, parse, task
from hypothesis import given
from hypothesis import strategies as st

from celery_inflight.core.compare import compare, compare_signatures, guess_renames
from celery_inflight.core.jobs import failures
from celery_inflight.core.models import Severity

E, W = Severity.ERROR, Severity.WARNING


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        ("a", "a", set()),
        ("a", "a, b", {(E, "new-required-arg")}),
        ("a, b=1", "a, b", {(E, "became-required")}),
        ("a, b", "a", {(E, "arg-removed")}),
        ("a", "b", {(E, "arg-renamed")}),
        ("a, b", "b, a", {(E, "args-shifted")}),
        ("a, b", "a, *, b", {(E, "arg-keyword-only")}),
        ("a", "a, b=1", {(W, "new-optional-arg")}),
        ("a, b", "a, b=1", {(W, "became-optional")}),
        ("a, *, b", "a, b", {(W, "rolling-deploy")}),
        ("a, *args", "a", {(W, "varargs-removed")}),
        ("a, b=1", "a, c=2, b=1", {(E, "args-shifted"), (W, "new-optional-arg")}),
        ("a, b=1", "a, b=2", set()),
    ],
)
def test_signature_rules(old, new, expected):
    issues = compare_signatures(one(old), one(new))
    assert {(i.severity, i.rule) for i in issues} == expected
    assert len(issues) == len(expected)


def test_a_new_wrapper_decorator_makes_errors_uncertain():
    [issue] = compare_signatures(one("a"), one("a, *, ctx", deco="@shared_task\n@with_ctx"))
    assert (issue.severity, issue.rule) == (W, "new-required-arg")
    assert "@with_ctx" in issue.message
    [issue] = compare_signatures(
        one("a", deco="@shared_task\n@with_ctx"), one("a, *, b", deco="@shared_task\n@with_ctx")
    )
    assert issue.severity is E


def test_swapped_arguments_show_the_silent_case():
    [issue] = compare_signatures(one("a, b"), one("b, a"))
    assert "wrong data" in issue.message
    assert issue.example == "job.delay(<a>, <b>)"


def rules(old, new):
    return [(i.rule, i.severity) for i in compare(old, new)]


def test_moved_task():
    old = parse(task("a"), "app/tasks.py", "app.tasks")
    new = parse(task("a"), "app/mail.py", "app.mail")
    [issue] = compare(old, new)
    assert issue.rule == "task-renamed"
    assert 'name="app.tasks.job"' in issue.fix


def test_moved_task_that_keeps_its_name_is_safe():
    old = parse(task("a"), "app/tasks.py", "app.tasks")
    new = parse(task("a", deco='@shared_task(name="app.tasks.job")'), "app/mail.py", "app.mail")
    assert compare(old, new) == []


def test_renamed_function_with_same_body():
    body = "    x = a + 1\n    return x"
    assert rules(parse(task("a", body)), parse(task("a", body, name="better"))) == [("task-renamed", E)]


def test_removed_task_is_a_warning_and_not_matched_to_an_unrelated_one():
    old = parse(task("a", "    x = a + 1\n    return x"))
    new = parse(task("z", "    while z:\n        print(z)\n    raise ValueError", name="other"))
    assert rules(old, new) == [("task-removed", W)]


def test_ignore_comment():
    new = parse(f"{HEADER}@shared_task\n# inflight: ignore[new-required-arg]\ndef job(a, b):\n    return 1\n")
    assert compare(parse(task("a")), new) == []
    other = parse(f"{HEADER}@shared_task\ndef job(a, b):  # inflight: ignore[arg-removed]\n    return 1\n")
    assert rules(parse(task("a")), other) == [("new-required-arg", E)]


@st.composite
def signatures(draw):
    names = draw(st.lists(st.sampled_from("abcd"), unique=True, max_size=4))
    split = draw(st.integers(0, len(names)))
    required = draw(st.integers(0, split))
    parts = [n if i < required else f"{n}=0" for i, n in enumerate(names[:split])]
    if names[split:]:
        parts.append("*")
        parts += [n + draw(st.sampled_from(["", "=0"])) for n in names[split:]]
    return ", ".join(parts)


@given(signatures(), signatures())
def test_an_error_is_reported_exactly_when_some_queued_job_breaks(old, new):
    a, b = one(old), one(new)
    errors = [i for i in compare_signatures(a, b) if i.severity is E]
    assert bool(errors) == bool(failures(a.signature, b.signature, guess_renames(a.signature, b.signature)))


@given(signatures())
def test_identical_signatures_are_always_safe(params):
    assert isinstance(one(params).signature, inspect.Signature)
    assert compare_signatures(one(params), one(params)) == []
