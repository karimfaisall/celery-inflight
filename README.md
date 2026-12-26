# celery-inflight

[![CI](https://github.com/karimfaisall/celery-inflight/actions/workflows/ci.yml/badge.svg)](https://github.com/karimfaisall/celery-inflight/actions/workflows/ci.yml)

**Your tests pass, and the deploy still breaks the jobs already waiting in the queue.**

Tests only see the new code. A Celery queue still holds jobs written by the old code, and new workers pick them up
seconds after a deploy. Some crash. The worst ones run without an error, on the wrong data.

`inflight` compares your branch with what is deployed and tells you before you merge.

![A full refund that was waiting in the queue becomes a 2% refund after the deploy, and inflight catches it](docs/demo.gif)

This is a real run with a real Celery worker. Try it yourself with
[`python examples/broken_deploy.py`](examples/broken_deploy.py).

## Does this happen in real projects?

I ran it on the history of 10 open-source projects, including Saleor, Superset, Dify and Read the Docs:
**38,922 commits, 56 errors in 35 commits**. For 42 of those errors it also found the code that queues such a job.
[See every finding](docs/scan.md), and why a finding doesn't mean there was an outage.

One of them is in Read the Docs. A commit added a required argument at the front of a task:

```text
readthedocs/projects/tasks/utils.py:195  ERROR  new-required-arg  readthedocs.projects.tasks.utils.set_builder_scale_in_protection
  'build_id' is a new required argument. Queued jobs don't have it and will crash.
  Example: set_builder_scale_in_protection.delay(builder=<builder>, protected_from_scale_in=<protected_from_scale_in>)
  Queued today by: readthedocs/projects/tasks/builds.py:432, readthedocs/projects/tasks/builds.py:785
  Fix: Give 'build_id' a default and handle it. Make it required in a later deploy.
```

Two days later the maintainers merged
["Avoid breaking change on task signature"](https://github.com/readthedocs/readthedocs.org/commit/2df4d9971),
"just to avoid breaking builds while deploying tomorrow". They moved the argument to the end and gave it a default,
which is the fix the tool suggests.

## Quick start

```bash
pip install git+https://github.com/karimfaisall/celery-inflight
inflight check main
```

It has no dependencies, never imports or runs your code, and doesn't need Celery installed.
Exit codes: `0` no errors, `1` problems found, `2` the check couldn't run.

As a GitHub Action, problems show up on the changed lines and in the run summary:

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
      - uses: karimfaisall/celery-inflight@main
```

## What it finds

| Rule | What happens | Level |
|---|---|---|
| `new-required-arg` | Queued jobs don't have the argument and crash | error |
| `became-required` | Queued jobs that relied on the default crash | error |
| `arg-removed` | Queued jobs that still pass it crash | error |
| `arg-renamed` | Keyword jobs crash, positional jobs put the old value under the new name | error |
| `args-shifted` | Jobs **run without an error but with wrong data**, or crash | error |
| `arg-keyword-only` | Jobs that pass it by position crash | error |
| `task-renamed` | Task was renamed or moved, so workers throw queued jobs away | error |
| `task-removed` | Same, but it may be intended | warning |
| `new-optional-arg` | Old workers crash if new code sends it during the deploy | warning |
| `became-optional` | Old workers crash if new code leaves it out during the deploy | warning |
| `varargs-removed` | Jobs that carry extra arguments crash | warning |
| `rolling-deploy` | Other calls that old workers can't handle during the deploy | warning |

An argument error becomes a warning only when the tool can read every caller in your repo and none of them sends a job
that would break. If it finds no caller, or one it can't read, the error stays. It follows `.delay()`,
`.apply_async()`, signatures, renamed imports, `send_task("name")` and beat schedules.

Use `--strict` to fail on warnings too. To accept one finding, add a comment above the function:
`# inflight: ignore[arg-removed]`.

## How it works

```mermaid
flowchart LR
    git[(git: deployed<br>and new version)] --> parse[Read tasks<br>from source]
    parse --> shapes[List every shape<br>a queued job can have]
    shapes --> bind[Bind each one to<br>the new signature]
    bind --> evidence[Look for code that<br>queues such a job]
    evidence --> report[Report]
```

Most of the work is in the middle: the tool doesn't compare signatures with a list of patterns. It builds the jobs
the old code could have queued and checks what Python would do with each of them. That is how it finds values that
land in the wrong argument, and not only crashes.

The predictions are [tested against a real Celery worker](tests/test_real_celery.py), and property-based tests check
that an error is reported exactly when some job would break.

[The design doc](docs/design.md) explains the decisions, what was left out and why.

## AI fixer (optional)

```bash
pip install "celery-inflight[ai] @ git+https://github.com/karimfaisall/celery-inflight"
export ANTHROPIC_API_KEY=...
inflight fix main           # show a proposed fix
inflight fix main --write   # save it
```

A model writes a version that accepts old and new jobs. **Its answer is not trusted.** The code is never run, and it
is rejected unless all of this holds:

- every shape of job the old code could queue still works
- every call written for the new code still works
- name, decorators and function calls are unchanged
- an argument that can now be `None` is checked for `None`

If a check fails, the reason goes back to the model, up to three tries. You still need to review the fallback value:
the checker knows whether a job will run, not whether "EUR" is the right currency.

Only the old and new source of the broken task is sent to Anthropic. `check` never uses the network.
[`evals/run.py`](evals/run.py) measures the fixer on 12 broken tasks.

## Limits

- It checks names and arguments, not meaning. Changing `amount` from euros to cents looks safe to it.
- Class-based tasks (`class MyTask(Task)`) aren't covered, and task names built at runtime are skipped.
- Callers are matched by name, so two tasks with the same function name can be mixed up.
- Callers in other repositories aren't seen. If other services queue your tasks, use `--strict`.
- If your Celery app variable isn't `app`, `celery` or `celery_app`, pass `--app-name yourname`.

## Development

```bash
pip install -e ".[dev]"
pytest && ruff check . && mypy
```

MIT license.
