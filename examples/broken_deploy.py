"""A deploy that passes its tests and still gives customers the wrong refund.

    pip install -e ".[dev]"
    python examples/broken_deploy.py

Everything here is real: the tests run, a job is queued by the old code, and a Celery worker
that only has the new code picks it up. Then inflight looks at the same change.
"""

from __future__ import annotations

import logging
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from celery import Celery
from celery.contrib.testing.worker import start_worker
from celery.signals import task_success

OLD = """from celery import shared_task

@shared_task
def refund(order_id, attempt=1):
    return f"order {order_id}: refunded 100%"
"""
NEW = """from celery import shared_task

@shared_task
def refund(order_id, percent=100, attempt=1):
    return f"order {order_id}: refunded {percent}%"
"""
OLD_CALLER = "from tasks import refund\n\ndef retry_refund(order_id):\n    refund.delay(order_id, 2)\n"
NEW_CALLER = OLD_CALLER.replace("2)", "attempt=2)")
TEST = 'from tasks import refund\n\ndef test_full_refund():\n    assert refund(1042, attempt=2).endswith("100%")\n'


def app_with(source: str) -> Any:
    app = Celery("shop", broker="memory://", set_as_current=False)
    scope: dict[str, Any] = {"__name__": "tasks"}
    exec(source.replace("from celery import shared_task", "").replace("@shared_task", ""), scope)
    return app, app.task(name="tasks.refund", shared=False)(scope["refund"])


def deploy_while_a_job_waits() -> str:
    results: list[str] = []

    def done(result: str, **_: Any) -> None:
        results.append(result)

    task_success.connect(done)
    _, old_task = app_with(OLD)
    old_task.delay(1042, 2)  # full refund, second attempt
    new_app, _ = app_with(NEW)
    with start_worker(new_app, pool="solo", perform_ping_check=False, loglevel="CRITICAL"):
        deadline = time.time() + 20
        while not results and time.time() < deadline:
            time.sleep(0.02)
    return results[0]


def main() -> int:
    logging.disable(logging.CRITICAL)
    with tempfile.TemporaryDirectory() as folder:

        def run(*command: str) -> subprocess.CompletedProcess[str]:
            return subprocess.run(command, cwd=folder, capture_output=True, text=True)

        def write(**files: str) -> None:
            for name, text in files.items():
                Path(folder, f"{name}.py").write_text(text)

        run("git", "init", "-q", "-b", "main")
        write(tasks=OLD, billing=OLD_CALLER)
        run("git", "add", "-A")
        run("git", "-c", "user.name=demo", "-c", "user.email=demo@example.com", "commit", "-qm", "deployed")
        write(tasks=NEW, billing=NEW_CALLER, test_tasks=TEST)

        print("1. A new 'percent' argument is added to refund(). Do the tests pass?\n")
        print("  ", run(sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider").stdout.strip().splitlines()[-1])
        print("\n2. Deploy it while refund.delay(1042, 2) is waiting: a full refund, attempt 2.\n")
        print("  ", deploy_while_a_job_waits(), " <- no exception, no retry, no alert")
        print("\n3. What inflight says before the merge:\n")
        check = run(sys.executable, "-m", "celery_inflight", "check", "main")
        print("\n".join(f"   {line}" if line else "" for line in check.stdout.splitlines()))
        return 0 if check.returncode == 1 else 1


if __name__ == "__main__":
    raise SystemExit(main())
