from __future__ import annotations

import argparse
import difflib
import os
import sys
from pathlib import Path

from . import __version__, fixer
from .check import Report, check
from .git import GitError, Repo
from .output import FORMATS, markdown
from .parser import DEFAULT_APP_NAMES


def main(argv: list[str] | None = None) -> int:
    """Exit code 0: safe. 1: problems found. 2: the check itself couldn't run."""
    args = _parser().parse_args(argv)
    names = DEFAULT_APP_NAMES | set(args.app_name)
    try:
        with Repo(args.repo) as repo:
            head = getattr(args, "head", None)
            report = check(repo, args.base, head, names, args.include_tests)
            return _check(args, report) if args.command == "check" else _fix(args, repo, report)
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
    f.add_argument("--model", default=fixer.DEFAULT_MODEL)
    f.add_argument("--write", action="store_true", help="save verified fixes (default: only show them)")
    return parser


def _check(args: argparse.Namespace, report: Report) -> int:
    print(FORMATS[args.format](report))
    if args.format == "github" and (path := os.environ.get("GITHUB_STEP_SUMMARY")):
        with open(path, "a", encoding="utf-8") as file:
            file.write(markdown(report) + "\n")
    return int(bool(report.issues if args.strict else report.errors))


def _fix(args: argparse.Namespace, repo: Repo, report: Report) -> int:
    base = repo.merge_base(repo.commit(args.base), "HEAD")
    old = {t.name: t for t in report.old}
    broken = {i.task for i in report.errors if i.rule != "task-renamed"}
    # Bottom of each file first, so earlier line numbers stay valid while writing.
    todo = sorted(
        (t for t in report.new if t.name in broken and args.task in (None, t.name, t.func_name)),
        key=lambda t: (t.path, -t.line),
    )
    renamed = [i for i in report.errors if i.rule == "task-renamed"]
    for issue in renamed:
        print(f"{issue.path}:{issue.line}  no AI needed. {issue.fix}")
    if not todo:
        print("No broken task arguments to fix.")
        return int(bool(renamed))

    model: fixer.Model | None = None
    failed = len(renamed)
    for task in todo:
        print(f"\n{task.path}:{task.line}  {task.name}")
        before = old.get(task.name)
        if before is None:
            print("  Restore the task's name first, then run this again.")
            failed += 1
            continue
        if reason := fixer.why_not_fixable(before, task):
            print(f"  Can't fix this one: {reason}.")
            failed += 1
            continue
        if model is None:
            print(f"  Sending this task's old and new source to {args.model} (Anthropic).")
            model = fixer.Anthropic(args.model)
        file = repo.root / task.path
        text = file.read_bytes().decode("utf-8")
        old_text = repo.read(base, before.path) or ""
        try:
            fix = fixer.propose(before, task, old_text, text, model)
        except Exception as exc:  # network, auth and rate limit errors from the SDK
            raise RuntimeError(f"the model call failed: {exc}") from exc
        if fix.code is None:
            print(f"  No safe version after {fix.attempts} tries: {'; '.join(fix.problems)}")
            failed += 1
            continue
        fixed = fixer.splice(text, task, fix.code)
        diff = difflib.unified_diff(text.splitlines(), fixed.splitlines(), task.path, task.path, lineterm="")
        print("\n".join(diff))
        print(f"\n  Verified against old jobs and new callers (try {fix.attempts}). {fix.note}")
        if args.write:
            Path(file).write_bytes(fixed.encode("utf-8"))
            print("  Saved.")
    if model:
        print(f"\nTokens: {model.usage.input_tokens} in, {model.usage.output_tokens} out.")
    if not args.write:
        print("Nothing was changed. Add --write to save. Review the fallback values either way.")
    return int(bool(failed))
