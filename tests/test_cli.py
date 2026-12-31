import json

import pytest
from helpers import HEADER, class_task, task

from celery_inflight.cli import main

PKG = {"app/__init__.py": "", "app/views.py": "from .tasks import job\n\njob.delay(1)\n"}


def test_working_tree_check(git, capsys):
    git.commit(PKG | {"app/tasks.py": task("a")})
    assert main(["check", "--repo", str(git.root)]) == 0
    git.write({"app/tasks.py": task("a, b")})
    assert main(["check", "--repo", str(git.root)]) == 1
    out = capsys.readouterr().out
    assert "app/tasks.py:4  ERROR  new-required-arg  app.tasks.job" in out


def test_warnings_only_fail_in_strict_mode(git):
    git.commit(PKG | {"app/tasks.py": task("a")})
    git.write({"app/tasks.py": task("a, b=1")})
    assert main(["check", "--repo", str(git.root)]) == 0
    assert main(["check", "--strict", "--repo", str(git.root)]) == 1


def test_moved_to_a_new_untracked_file(git, capsys):
    git.commit(PKG | {"app/tasks.py": task("a")})
    git.write({"app/tasks.py": HEADER, "app/mail.py": task("a")})
    assert main(["check", "--format", "json", "--repo", str(git.root)]) == 1
    [issue] = json.loads(capsys.readouterr().out)["issues"]
    assert (issue["rule"], issue["path"]) == ("task-renamed", "app/mail.py")


def test_branch_is_compared_with_where_it_started(git):
    """Changes made on main after branching must not be blamed on the branch."""
    git.commit(PKG | {"app/tasks.py": task("a")})
    git("checkout", "-qb", "feature")
    git.commit({"readme.md": "hi"})
    git("checkout", "-q", "main")
    git.commit({"app/tasks.py": task("a, b")})
    git("checkout", "-q", "feature")
    assert main(["check", "main", "--repo", str(git.root)]) == 0
    assert main(["check", "feature", "--head", "main", "--repo", str(git.root)]) == 1


def test_test_files_are_skipped_by_default(git):
    git.commit({"tests/test_x.py": task("a"), "v.py": "job.delay(1)"})
    git.write({"tests/test_x.py": task("a, b")})
    assert main(["check", "--repo", str(git.root)]) == 0
    assert main(["check", "--include-tests", "--repo", str(git.root)]) == 1


def test_broken_file_is_reported_not_crashed_on(git, capsys):
    git.commit(PKG | {"app/tasks.py": task("a")})
    git.write({"app/tasks.py": "def task(:"})
    assert main(["check", "--repo", str(git.root)]) == 0
    assert "Skipped app/tasks.py" in capsys.readouterr().out


@pytest.mark.parametrize("ref", ["nope", "--output=/tmp/x"])
def test_bad_ref_is_a_clear_error(git, capsys, ref):
    git.commit(PKG)
    assert main(["check", "--repo", str(git.root), "--", ref]) == 2
    assert "can't find" in capsys.readouterr().err


def test_github_output(git, capsys, monkeypatch, tmp_path_factory):
    summary = tmp_path_factory.mktemp("s") / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    git.commit(PKG | {"app/tasks.py": task("a")})
    git.write({"app/tasks.py": task("a, b")})
    main(["check", "--format", "github", "--repo", str(git.root), "--", "main"])
    assert capsys.readouterr().out.startswith("::error file=app/tasks.py,line=4,title=new-required-arg::")
    assert "new-required-arg" in summary.read_text()


@pytest.mark.parametrize(
    ("call", "old", "new", "code"),
    [
        ("job.delay(1)", "a, b=1", "a", 0),  # nobody sends the removed argument
        ("job.delay(1, 2)", "a, b=1", "a", 1),
        ("job.delay_on_commit(1, b=2)\njob.delay(1)", "a, b=1", "a", 1),
        ("job.delay_on_commit(1)", "a, b=1", "a", 0),
        ("job.apply_async_on_commit(args=[1], kwargs={'b': 2})\njob.delay(1)", "a, b=1", "a", 1),
        ("job.apply_async_on_commit((1,), countdown=5)", "a, b=1", "a", 0),
        ("job.apply_async((1,), {'b': 2}, countdown=5)", "a, b=1", "a", 1),
        ("job.apply_async(args=[1], countdown=5)", "a, b=1", "a", 0),
        ("job.delay(*stuff)", "a, b=1", "a", 1),  # can't tell, so stay strict
        ("chain(first.s(), job.s(b=1))", "a, b=1", "a", 1),
        ("tasks.job.si(1, 2)", "a, b", "b, a", 1),
        ("job.delay(a=1, b=2)", "a, b", "b, a", 0),  # keywords survive a reorder
        ("job.delay(1)", "user", "user_id", 1),
        ("app.send_task('app.tasks.job', (1, 2))", "a, b=1", "a", 1),
        ("app.send_task('app.tasks.job', args=[1], countdown=5)", "a, b=1", "a", 0),
        ("app.send_task('app.tasks.job', kwargs={'b': 2, 'a': 1})", "a, b=1", "a", 1),
        ("BEAT = {'x': {'task': 'app.tasks.job', 'schedule': 60, 'args': (1, 2)}}", "a, b=1", "a", 1),
        ("BEAT = {'x': {'task': 'app.tasks.job', 'schedule': 60, 'args': (1,)}}", "a, b=1", "a", 0),
        ("BEAT = {'x': {'task': 'app.tasks.job', 'schedule': 60}}", "a=1", "a", 1),
    ],
)
def test_real_callers_decide_how_serious_it_is(git, capsys, call, old, new, code):
    git.commit({"app/__init__.py": "", "app/views.py": f"\n{call}\n", "app/tasks.py": task(old)})
    git.write({"app/tasks.py": task(new)})
    assert main(["check", "--repo", str(git.root)]) == code
    if code and "*" not in call and ".s(" not in call:
        assert "Queued today by: app/views.py:2" in capsys.readouterr().out


@pytest.mark.parametrize(
    "call",
    [
        "from .tasks import job as send\nsend.delay(1, 2)",
        "from celery import signature\nsignature('app.tasks.job', args=(1, 2)).delay()",
        "app.send_task('app.tasks.job', *stuff)",
        "job(1, 2)",  # a direct call never enters the queue, so this counts as no caller
        "app.send_task('other.job', (1,))",
        "",
    ],
)
def test_an_unknown_or_missing_caller_stays_an_error(git, call):
    """The tool may only relax when it has seen every caller, never because it found none."""
    git.commit({"app/__init__.py": "", "app/views.py": call, "app/tasks.py": task("a, b=1")})
    git.write({"app/tasks.py": task("a")})
    assert main(["check", "--repo", str(git.root)]) == 1


@pytest.mark.parametrize(
    ("call", "code"),
    [
        ("from .tasks import job\njob.delay(1, 2)", 1),
        ("from .tasks import job\njob.delay(1)", 0),
        ("from .tasks import job as send\nsend.delay(1, 2)", 1),
        ("from .tasks import Job\nJob().delay(1, 2)", 1),
        ("from .tasks import Job\nJob().apply_async((1,))", 0),
        ("app.tasks['app.tasks.Job'].delay(1, 2)", 1),
        ("app.tasks[Job.name].delay(1)", 0),
        ("app.send_task(Job.name, (1, 2))", 1),
        ("", 1),
    ],
)
def test_callers_of_a_class_based_task(git, capsys, call, code):
    git.commit({"app/__init__.py": "", "app/views.py": call, "app/tasks.py": class_task("self, a, b=1")})
    git.write({"app/tasks.py": class_task("self, a")})
    assert main(["check", "--repo", str(git.root)]) == code
    out = capsys.readouterr().out
    assert "arg-removed  app.tasks.Job" in out
    assert "Queued today by: app/views.py" in out or not (code and call)


def test_renaming_a_class_loses_its_queued_jobs(git, capsys):
    source = class_task("self, a").replace("return 1", "a += 1\n        return a")
    git.commit(PKG | {"app/tasks.py": source})
    git.write({"app/tasks.py": source.replace("Job", "Better")})
    assert main(["check", "--repo", str(git.root)]) == 1
    assert 'set name="app.tasks.Job" on the task' in capsys.readouterr().out


def test_turning_a_class_into_a_function_is_compared(git, capsys):
    git.commit(PKG | {"app/tasks.py": class_task("self, a", '    name = "app.tasks.job"\n')})
    git.write({"app/tasks.py": task("a, b")})
    assert main(["check", "--repo", str(git.root)]) == 1
    assert "new-required-arg  app.tasks.job" in capsys.readouterr().out


def test_a_class_can_silence_a_rule(git):
    git.commit(PKG | {"app/tasks.py": class_task("self, a")})
    git.write({"app/tasks.py": class_task("self, a, b", "    # inflight: ignore[new-required-arg]\n")})
    assert main(["check", "--repo", str(git.root)]) == 0


def test_an_aliased_import_is_followed(git, capsys):
    git.commit(PKG | {"app/views.py": "from .tasks import job as send\nsend.delay(1)", "app/tasks.py": task("a, b=1")})
    git.write({"app/tasks.py": task("a")})
    assert main(["check", "--repo", str(git.root)]) == 0
    assert "None of the callers" in capsys.readouterr().out


def test_keyword_callers_are_not_evidence_for_a_position_change(git, capsys):
    git.commit({"app/__init__.py": "", "app/views.py": "job.delay(a=1)", "app/tasks.py": task("a")})
    git.write({"app/tasks.py": task("x, a")})
    main(["check", "--format", "json", "--repo", str(git.root)])
    issues = json.loads(capsys.readouterr().out)["issues"]
    assert {i["rule"]: i["severity"] for i in issues} == {"new-required-arg": "error", "args-shifted": "warning"}
