import pytest
from helpers import parse, task

from celery_inflight.core.parser import module_name


def names(source):
    return [t.name for t in parse(source)]


@pytest.mark.parametrize(
    "source",
    [
        "from celery import shared_task\n@shared_task\ndef job(): ...",
        "from celery import shared_task as st\n@st(bind=False)\ndef job(): ...",
        "import celery\n@celery.shared_task\ndef job(): ...",
        "from x import app\n@app.task\ndef job(): ...",
        "from celery import Celery\nqueue = Celery('q')\n@queue.task()\nasync def job(): ...",
        "from shop.celery import task\n@task\ndef job(): ...",
        "import x\n@x.celery_app.task\ndef job(): ...",
    ],
)
def test_finds_tasks(source):
    assert names(source) == ["app.tasks.job"]


@pytest.mark.parametrize(
    "source",
    [
        "from invoke import task\n@task\ndef job(c): ...",
        "from airflow.decorators import dag\n@dag.task\ndef job(): ...",
        "from other import shared_task\n@shared_task\ndef job(): ...",
        "def task(): ...",
    ],
)
def test_ignores_other_frameworks(source):
    assert names(source) == []


def test_explicit_and_dynamic_names():
    assert names(task("a", deco='@shared_task(name="billing.send")')) == ["billing.send"]
    [dynamic] = parse(task("a", deco="@shared_task(name=PREFIX + 'x')"))
    assert dynamic.dynamic_name


def test_bind_drops_self():
    [t] = parse(task("self, a, b=1, *, c=2, **kw", deco="@shared_task(bind=True)"))
    assert str(t.signature) == "(a, b=1, *, c=2, **kw)"


def test_module_name():
    dirs = {"backend/shop", "backend/shop/jobs"}
    assert module_name("backend/shop/jobs/mail.py", dirs) == "shop.jobs.mail"
    assert module_name("backend/shop/jobs/__init__.py", dirs) == "shop.jobs"
    assert module_name("src/worker/tasks.py", set()) == "worker.tasks"
    assert module_name("tasks.py", set()) == "tasks"
