"""Run the checker over the git history of real projects.

    git clone --shallow-since=2025-01-01 https://github.com/saleor/saleor
    python scripts/scan_history.py saleor --json findings.json

Each commit on the main branch is compared with the one before it. A finding means: if these two
versions had been deployed back to back while matching jobs were queued, those jobs would have
broken. It doesn't prove that anything went wrong in production.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from celery_inflight.check import check
from celery_inflight.core.models import Severity
from celery_inflight.core.parser import DEFAULT_APP_NAMES
from celery_inflight.git import Repo


def scan(path: str, app_names: frozenset[str]) -> dict:
    findings, commits, touched = [], 0, 0
    with Repo(path) as repo:
        shallow = repo.root / ".git" / "shallow"
        cut = set(shallow.read_text().split()) if shallow.exists() else set()
        log = repo.run("log", "--first-parent", "--format=%H%x09%P%x09%cs%x09%s").splitlines()
        python = set(repo.run("log", "--first-parent", "-m", "--format=%H", "--", "*.py").split())
        for line in log:
            commit, parents, date, title = line.split("\t", 3)
            if not parents or commit in cut:
                continue
            commits += 1
            if commit not in python:
                continue
            report = check(repo, parents.split()[0], commit, app_names, use_merge_base=False)
            touched += bool(report.checked)
            findings += [{"commit": commit, "date": date, "title": title, **i.as_dict()} for i in report.issues]
    return {"project": Path(path).resolve().name, "commits": commits, "touched": touched, "findings": findings}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("repos", nargs="+")
    parser.add_argument("--app-name", action="append", default=[])
    parser.add_argument("--json", help="write every finding here")
    args = parser.parse_args()
    results = []
    print("| Project | Commits | Changed a task file | Errors | Commits with errors | Warnings |")
    print("|---|---|---|---|---|---|")
    for path in args.repos:
        r = scan(path, DEFAULT_APP_NAMES | set(args.app_name))
        results.append(r)
        errors = [f for f in r["findings"] if f["severity"] == Severity.ERROR.value]
        row = (len(errors), len({f["commit"] for f in errors}), len(r["findings"]) - len(errors))
        print(f"| {r['project']} | {r['commits']} | {r['touched']} | {row[0]} | {row[1]} | {row[2]} |", flush=True)
    rules = Counter(f["rule"] for r in results for f in r["findings"])
    print("\n" + "\n".join(f"- {rule}: {n}" for rule, n in rules.most_common()), file=sys.stderr)
    if args.json:
        Path(args.json).write_text(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
