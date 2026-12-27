"""Check the predictions against a real Celery worker.

Jobs are queued by an app that has the old task, then a worker that only has the new code
picks them up. What happens must match what the tool says will happen.
"""

import pytest

celery = pytest.importorskip("celery")

from celery.contrib.testing.worker import start_worker  # noqa: E402
from celery.signals import task_failure, task_success, task_unknown  # noqa: E402
from helpers import one  # noqa: E402

from celery_inflight.core.jobs import failures, job_shapes  # noqa: E402

CASES = [
    ("a", "a, b"),
    ("a", "a, b=None"),
    ("a, b=None", "a, b"),
    ("a, b", "a"),
    ("a, b", "b, a"),
    ("a, b=None", "a, c=None, b=None"),
    ("a", "z"),
    ("a", "x, a"),
    ("a, b", "a, *, b"),
    ("a, b=None, c=None", "a, c=None"),
    ("a, b", "a, **kw"),
    ("a, b", "*args"),
]


def make_app(params: str, name: str = "job", style: str = "function"):
    app = celery.Celery("test", broker="memory://", backend="cache+memory://", set_as_current=False)
    scope: dict = {"__name__": "jobs", "Task": celery.Task}
    if style == "class":
        body = "values = dict(locals())\n        del values['self']\n        return values"
        exec(f"class Job(Task):\n    name = {name!r}\n    def run(self, {params}):\n        {body}", scope)
        app.register_task(scope["Job"]())
        return app
    exec(f"def job({params}):\n    return dict(locals())", scope)
    app.task(name=name, shared=False)(scope["job"])
    return app


def run(old: str, new: str, calls, new_name: str = "job", style: str = "function"):
    """Queue ``calls`` with the old app, run a worker with the new one, return what happened."""
    results: dict = {}

    def ok(sender, result, **_):
        results[sender.request.id] = result

    def crashed(task_id, exception, **_):
        results[task_id] = type(exception).__name__

    def unknown(id, **_):
        results[id] = "thrown away"

    task_success.connect(ok)
    task_failure.connect(crashed)
    task_unknown.connect(unknown)
    try:
        sender = make_app(old, style=style).tasks["job"]
        ids = [sender.apply_async(c.args, {k: k for k in c.kwargs}).id for c in calls]
        receiver = make_app(new, new_name, style)
        last = receiver.tasks[new_name]
        with start_worker(receiver, pool="solo", perform_ping_check=False, loglevel="CRITICAL"):
            import time

            end = time.time() + 20
            while len(results) < len(ids) and time.time() < end:
                time.sleep(0.02)
        assert last is not None
        return [results.get(i, "never ran") for i in ids]
    finally:
        task_success.disconnect(ok)
        task_failure.disconnect(crashed)
        task_unknown.disconnect(unknown)


@pytest.mark.parametrize(
    ("old", "new", "style"), [(*c, "function") for c in CASES] + [(*c, "class") for c in CASES[:6]]
)
def test_predictions_match_a_real_worker(old, new, style):
    a, b = one(old).signature, one(new).signature
    calls = list(job_shapes(a))
    predicted = {f.job: f for f in failures(a, b)}
    for call, actual in zip(calls, run(old, new, calls, style=style), strict=True):
        expected = predicted.get(call)
        if expected and expected.kind == "crash":
            assert actual == "TypeError", call
            continue
        assert isinstance(actual, dict), (call, actual)
        landed = {(v, k) for k, v in actual.items() if isinstance(v, str) and v != k}
        assert landed == set(expected.wrong if expected else ()), call


def test_jobs_for_a_renamed_task_are_thrown_away():
    calls = list(job_shapes(one("a").signature))
    assert set(run("a", "a", calls, new_name="better")) == {"thrown away"}
