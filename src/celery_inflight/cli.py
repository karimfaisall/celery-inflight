from __future__ import annotations

import argparse
import os
import sys

from . import __version__
from .check import Report, check
from .core.parser import DEFAULT_APP_NAMES
from .fix.model import DEFAULT_MODEL
from .fix.workflow import fix
from .git import GitError, Repo
from .output import FORMATS, markdown


def main(argv: list[str] | None = None) -> int:
    """Exit code 0: safe. 1: problems found. 2: the check itself couldn't run."""
    args = _parser().parse_args(argv)
    names = DEFAULT_APP_NAMES | set(args.app_name)
    try:
        with Repo(args.repo) as repo:
            head = getattr(args, "head", None)
            report = check(repo, args.base, head, names, args.include_tests)
            if args.command == "check":
                return _check(args, report)
            return fix(repo, args.base, report, only=args.task, model_name=args.model, write=args.write)
    except (GitError, RuntimeError, OSError) as exc:
        print(f"inflight: {exc}", file=sys.stderr)
        return 2


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="inflight", description="Find Celery changes that break queued jobs.")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("base", nargs="?", default="main", help="what is deployed now (default: main)")
    shared.add_argument("--repo", default=".", help="path to the git repository")
    shared.add_argument("--app-name", action="append", default=[], help="extra variable name of your Celery app")
    shared.add_argument("--include-tests", action="store_true", help="also look at tasks in test files")

    c = sub.add_parser("check", parents=[shared], help="compare your code with what is deployed")
    c.add_argument("--head", help="commit or branch to check (default: your working files)")
    c.add_argument("--format", choices=sorted(FORMATS), default="text")
    c.add_argument("--strict", action="store_true", help="fail on warnings too")

    f = sub.add_parser("fix", parents=[shared], help="let AI write a safe version, then verify it")
    f.add_argument("--task", help="only fix this task (function name or full task name)")
    f.add_argument("--model", default=DEFAULT_MODEL)
    f.add_argument("--write", action="store_true", help="save verified fixes (default: only show them)")
    return parser


def _check(args: argparse.Namespace, report: Report) -> int:
    print(FORMATS[args.format](report))
    if args.format == "github" and (path := os.environ.get("GITHUB_STEP_SUMMARY")):
        with open(path, "a", encoding="utf-8") as file:
            file.write(markdown(report) + "\n")
    return int(bool(report.issues if args.strict else report.errors))
