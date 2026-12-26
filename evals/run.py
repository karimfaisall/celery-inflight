"""Measure the AI fixer: how often it produces a version that passes, in how many tries, at what cost.

    export ANTHROPIC_API_KEY=...
    python evals/run.py --price-in 3 --price-out 15    # dollars per million tokens, from the pricing page

Passing means the signature is safe and nothing obvious was dropped. Whether the fallback value makes
business sense still needs a person, so the full answers are saved for you to read.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from cases import CASES

from celery_inflight.core.parser import parse_tasks
from celery_inflight.fix.model import DEFAULT_MODEL, Anthropic
from celery_inflight.fix.propose import propose


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--price-in", type=float, help="price per million input tokens")
    parser.add_argument("--price-out", type=float, help="price per million output tokens")
    parser.add_argument("--out", default="evals/results.json")
    args = parser.parse_args()
    model = Anthropic(args.model)
    rows = []
    for name, old, new in CASES:
        [a], [b] = parse_tasks(old, "tasks.py", "tasks"), parse_tasks(new, "tasks.py", "tasks")
        fix = propose(a, b, old, new, model)
        passed = fix.code is not None
        rows.append({"case": name, "passed": passed, **vars(fix)})
        print(f"{'pass' if passed else 'FAIL'}  tries={fix.attempts}  {name}", flush=True)
    good = [r for r in rows if r["passed"]]
    first = sum(r["attempts"] == 1 for r in good)
    print(f"\n{len(good)}/{len(rows)} passed, {first} on the first try")
    usage = model.usage
    print(f"{usage.input_tokens} input and {usage.output_tokens} output tokens")
    if args.price_in is not None and args.price_out is not None:
        cost = (usage.input_tokens * args.price_in + usage.output_tokens * args.price_out) / 1e6
        print(f"${cost:.4f} in total, ${cost / len(rows):.4f} per task")
    Path(args.out).write_text(json.dumps({"model": args.model, "results": rows}, indent=2))


if __name__ == "__main__":
    main()
