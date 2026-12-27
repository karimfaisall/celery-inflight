# celery-inflight

[![CI](https://github.com/karimfaisall/celery-inflight/actions/workflows/ci.yml/badge.svg)](https://github.com/karimfaisall/celery-inflight/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/celery-inflight)](https://pypi.org/project/celery-inflight/)

**Your tests pass, and the deploy still breaks the jobs already waiting in the queue.**

Tests only see the new code. The queue still holds jobs written by the old code, and new workers pick them up right
after a deploy. Some crash. The worst ones run without an error, on the wrong data.

`inflight` compares your branch with what is deployed and tells you before you merge.

![A full refund that was waiting in the queue becomes a 2% refund after the deploy, and inflight catches it](docs/demo.gif)

## Try it

In any git repo that uses Celery:

```bash
pip install celery-inflight
inflight check main    # or whichever branch is deployed
```

It has no dependencies and never runs your code. With uv you can skip the install: `uvx celery-inflight check main`.

## Use it on every pull request

```yaml
on: pull_request
permissions:
  contents: read
jobs:
  queue-safety:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
        with:
          fetch-depth: 0 # needed to compare with the base branch
      - uses: karimfaisall/celery-inflight@v0.1.0
```

## Does this happen in real projects?

Yes. In **38,922 commits** from 10 open-source projects, including Saleor, Superset and Dify, it found
**56 errors**. [See every one](docs/scan.md), and why an error
doesn't mean there was an outage.

One was in Read the Docs, where a commit added a required argument to a task. Two days later the maintainers merged
["Avoid breaking change on task signature"](https://github.com/readthedocs/readthedocs.org/commit/2df4d9971), which is
the fix the tool suggests.

## Good to know

- It finds arguments that were added, removed, renamed or reordered, and tasks that were renamed or removed.
  [All 12 rules](docs/rules.md)
- It checks names and arguments, not meaning. Changing `amount` from euros to cents looks safe to it.
- It reads decorated functions and class-based tasks. It doesn't see callers in other repositories.
- `inflight fix` can ask an AI model for a safe version and checks the answer before showing it.
  [How that works](docs/fixer.md)
- The predictions are tested against a real Celery worker.
  [Design and trade-offs](docs/design.md)

To work on it: `pip install -e ".[dev]"`, then `pytest`.

MIT license.
