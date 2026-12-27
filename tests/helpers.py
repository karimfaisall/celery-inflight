import subprocess
from pathlib import Path

from celery_inflight.core.models import Task
from celery_inflight.core.parser import parse_tasks

HEADER = "from celery import shared_task\n\n"


def task(params: str, body: str = "    return 1", deco: str = "@shared_task", name: str = "job") -> str:
    return f"{HEADER}{deco}\ndef {name}({params}):\n{body}\n"


def class_task(params: str, extra: str = "", base: str = "Task") -> str:
    return (
        f"from celery import Task\nfrom .celery import app\n\n\nclass Job({base}):\n{extra}"
        f"    def run({params}):\n        return 1\n\n\njob = app.register_task(Job())\n"
    )


def parse(source: str, path: str = "app/tasks.py", module: str = "app.tasks") -> list[Task]:
    return parse_tasks(source, path, module)


def one(params: str, **kw: str) -> Task:
    return parse(task(params, **kw))[0]


class Git:
    def __init__(self, root: Path) -> None:
        self.root = root
        self("init", "-q", "-b", "main")
        self("config", "user.email", "t@example.com")
        self("config", "user.name", "t")
        self("config", "commit.gpgsign", "false")

    def __call__(self, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True, text=True).stdout

    def write(self, files: dict[str, str]) -> None:
        for path, text in files.items():
            file = self.root / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(text.encode())

    def commit(self, files: dict[str, str]) -> None:
        self.write(files)
        self("add", "-A")
        self("commit", "-qm", "x")
