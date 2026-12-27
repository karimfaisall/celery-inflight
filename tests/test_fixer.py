import pytest
from helpers import HEADER, class_task, one, parse, task

from celery_inflight.cli import main
from celery_inflight.fix import workflow
from celery_inflight.fix.model import Usage
from celery_inflight.fix.propose import propose
from celery_inflight.fix.verify import verify

GOOD = """@shared_task
def job(a, b=None):
    # inflight: remove after old jobs are gone
    if b is None:
        b = "EUR"
    send(a, b)"""
BODY = "    send(a, b)"


class Scripted:
    """Stands in for the real model and plays back fixed answers."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.usage = Usage()
        self.seen = []

    def reply(self, system, messages):
        self.seen.append([m["content"] for m in messages])
        return self.answers.pop(0)


def fenced(code):
    return f"```python\n{code}\n```\nUses EUR, please confirm."


OLD, NEW = one("a", body="    send(a, 'EUR')"), one("a, b", body=BODY)


def test_accepts_a_safe_version():
    assert verify(OLD, NEW, GOOD) == []


@pytest.mark.parametrize(
    ("code", "reason"),
    [
        (GOOD.replace("b=None", "b"), "queued job"),
        (GOOD.replace("a, b=None", "a"), "new caller"),
        (GOOD.replace("a, b=None", "b=None, a=None"), "queued job"),
        ("@shared_task\ndef job(a, b=None):\n    send(a, b)", "never checks"),
        ("@shared_task\ndef job(a, b='EUR'):\n    pass", "no longer calls send"),
        (GOOD.replace("def job", "def job2"), "still be called"),
        (GOOD.replace("@shared_task", "@shared_task(ignore_result=True)"), "decorators"),
        (GOOD + "\n\nimport os\nos.remove('x')", "exactly one function"),
        ("def job(:", "valid Python"),
    ],
)
def test_rejects_unsafe_versions(code, reason):
    assert reason in " ".join(verify(OLD, NEW, code))


def test_retries_with_the_checker_feedback():
    model = Scripted("no code", fenced(GOOD.replace("b=None", "b")), fenced(GOOD))
    fix = propose(OLD, NEW, task("a", "    send(a, 'EUR')"), task("a, b", BODY), model)
    assert (fix.code, fix.attempts, fix.note) == (GOOD, 3, "Uses EUR, please confirm.")
    assert "a queued job sending job.delay(<a>) still fails" in model.seen[2][-1]


def test_gives_up_after_the_last_try():
    fix = propose(OLD, NEW, task("a"), task("a, b", BODY), Scripted("x", "x"), tries=2)
    assert fix.code is None and fix.problems


def test_renamed_argument_can_accept_both_names():
    code = "@shared_task\ndef job(z=None, a=None):\n    z = a if z is None else z\n    send(z)"
    assert verify(one("a", body="    send(a)"), one("z", body="    send(z)"), code) == []


def test_swapped_arguments_are_refused_without_calling_the_model():
    fix = propose(one("a, b"), one("b, a"), "", "", Scripted())
    assert "same position" in fix.problems[0]


def test_class_based_tasks_are_refused_without_calling_the_model():
    [old], [new] = parse(class_task("self, a")), parse(class_task("self, a, b"))
    assert "class-based" in propose(old, new, "", "", Scripted()).problems[0]


@pytest.fixture
def broken_repo(git, monkeypatch):
    git.commit({"app/__init__.py": "", "app/views.py": "job.delay(1)", "app/tasks.py": task("a", "    send(a, 'EUR')")})
    git.write({"app/tasks.py": (task("a, b", BODY) + "\n\nKEEP = 'ü'\n").replace("\n", "\r\n")})
    model = Scripted(fenced(GOOD))
    monkeypatch.setattr(workflow, "Anthropic", lambda name: model)
    return git


def test_fix_only_shows_the_change_by_default(broken_repo, capsys):
    before = (broken_repo.root / "app/tasks.py").read_bytes()
    assert main(["fix", "--repo", str(broken_repo.root)]) == 0
    assert "+def job(a, b=None):" in capsys.readouterr().out
    assert (broken_repo.root / "app/tasks.py").read_bytes() == before


def test_fix_write_leaves_a_safe_file(broken_repo):
    assert main(["fix", "--write", "--repo", str(broken_repo.root)]) == 0
    text = (broken_repo.root / "app/tasks.py").read_bytes().decode()
    assert text == (HEADER + GOOD + "\n\n\nKEEP = 'ü'\n").replace("\n", "\r\n")
    assert main(["check", "--repo", str(broken_repo.root)]) == 0


def test_missing_key_is_a_clear_error(git, monkeypatch, capsys):
    pytest.importorskip("anthropic")
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(git.root))
    git.commit({"views.py": "job.delay(1)", "tasks.py": task("a")})
    git.write({"tasks.py": task("a, b")})
    assert main(["fix", "--repo", str(git.root)]) == 2
    assert "inflight:" in capsys.readouterr().err
