import pytest
from helpers import class_task, parse, task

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


@pytest.mark.parametrize(
    "source",
    [
        "from celery import Task\nclass Job(Task):\n    def run(self, a): ...",
        "import celery\nclass Job(celery.Task):\n    def run(self, a): ...",
        "from x import app\nclass Job(app.Task):\n    def run(self, a): ...",
        "from celery import Task\nclass B(Task):\n    abstract = True\n    def run(self, a): ...\nclass Job(B): ...",
        "from x import Base, app\nclass Job(Base):\n    def run(self, a): ...\napp.register_task(Job())",
        "from x import Base, app\nclass Job(Base):\n    def run(self, a): ...\nj = Job()\napp.register_task(j)",
    ],
)
def test_finds_class_based_tasks(source):
    [found] = parse(source)
    assert (found.name, str(found.signature)) == ("app.tasks.Job", "(a)")


@pytest.mark.parametrize(
    "source",
    [
        # only a base for decorated functions, which is how most projects use Task classes
        "from celery import Task\nclass Logged(Task):\n    def on_failure(self, *a): ...",
        "from celery import Task\nclass Base(Task):\n    abstract = True\n    def run(self): ...",
        "from luigi import Task\nclass Job(Task):\n    def run(self): ...",
        "class Job:\n    def run(self): ...",
    ],
)
def test_ignores_classes_that_are_not_tasks(source):
    assert names(source) == []


def test_a_decorated_function_with_a_class_base_is_one_task():
    source = "from celery import Task, shared_task\nclass B(Task): ...\n@shared_task(base=B)\ndef job(a): ..."
    [found] = parse(source)
    assert (found.name, found.is_class, str(found.signature)) == ("app.tasks.job", False, "(a)")


def test_class_based_names():
    [named] = parse(class_task("self, a", '    name = "billing.send"\n'))
    assert (named.name, named.instances, named.sender) == ("billing.send", ("job",), "job")
    [dynamic] = parse(class_task("self", "    name = PREFIX + 'x'\n"))
    assert dynamic.dynamic_name
    [inherited] = parse("from celery import Task\nclass Job(Task):\n    name = None\n    def run(self): ...")
    assert (inherited.name, inherited.sender) == ("app.tasks.Job", "Job()")
