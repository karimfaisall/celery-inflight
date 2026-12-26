# celery-inflight

**Find Celery task changes that break jobs already waiting in the queue.**

```python
# deployed now
@app.task
def send_invoice(user_id): ...


# your branch
@app.task
def send_invoice(user_id, currency): ...
```

Your tests pass, because they only see the new code. But jobs queued before the deploy don't carry `currency`,
so they crash the moment new workers pick them up. This tool compares your branch with what is deployed and tells
you before you merge.

## Quick start

```bash
pip install celery-inflight
inflight check main
```

This is the real output for a commit in Read the Docs:

```text
readthedocs/projects/tasks/utils.py:195  ERROR  new-required-arg  readthedocs.projects.tasks.utils.set_builder_scale_in_protection
  'build_id' is a new required argument. Queued jobs don't have it and will crash.
  Example: set_builder_scale_in_protection.delay(builder=<builder>, protected_from_scale_in=<protected_from_scale_in>)
  Queued today by: readthedocs/projects/tasks/builds.py:432, readthedocs/projects/tasks/builds.py:785
  Fix: Give 'build_id' a default and handle it. Make it required in a later deploy.

readthedocs/projects/tasks/utils.py:195  WARNING  args-shifted  readthedocs.projects.tasks.utils.set_builder_scale_in_protection
  Argument positions changed. Queued jobs that pass values by position will crash. None of the callers in this repo sends such a job.
  Example: set_builder_scale_in_protection.delay(<builder>, <protected_from_scale_in>)
  Fix: Restore the old order and add new arguments at the end, or create a new task with a new name.

1 error, 1 warning.
```

Two days after that commit, the maintainers merged a fix titled
["Avoid breaking change on task signature"](https://github.com/readthedocs/readthedocs.org/commit/2df4d9971):
they moved the new argument to the end and gave it a default. That is the same fix the tool suggests.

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

Argument errors become warnings when nothing in your repo queues a job that would break. Use `--strict` to fail on
warnings too. To accept one finding, add a comment above the function: `# inflight: ignore[arg-removed]`.

Exit codes: `0` safe, `1` problems found, `2` the check couldn't run.

## GitHub Action

```yaml
on: pull_request
permissions:
  contents: read
jobs:
  queue-safety:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0 # needed to compare with the base branch
      - uses: karimfaisall/celery-inflight@v0.1.0
```

Problems show up on the changed lines and in the run summary.

## AI fixer (optional)

```bash
pip install "celery-inflight[ai]"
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

If a check fails, the reason goes back to the model for another try, up to three times. You still need to review the
fallback value: the checker knows whether a job will run, not whether "EUR" is the right currency.

Only the old and new source of the broken task is sent to Anthropic. `check` never uses the network.

`python evals/run.py` measures the fixer on 12 broken tasks: how many pass, in how many tries, and the cost.

## Does it work on real code?

I ran it on 38,902 commits from 10 open-source projects, including Saleor, Superset, Dify and Read the Docs. It
found **48 errors in 32 commits**. For 38 of them it also found the code that queues such a job.
[See every finding](docs/scan.md), including why a finding doesn't mean there was an outage.

The predictions are also [tested against a real Celery worker](tests/test_real_celery.py): jobs are queued with the
old task and run by a worker that only has the new one.

## How it works

1. Read the changed files from both git versions and parse them with `ast`. Your code is never imported or run.
2. List every shape a queued job can have: by position, by keyword, with and without optional arguments.
3. Bind each one to the new signature. See if it's rejected, or if a value lands in the wrong argument.
4. Look for the code that queues the task, to separate real problems from theoretical ones.

No dependencies, and Celery doesn't need to be installed.

## Limits

- It checks names and arguments, not meaning. Changing `amount` from euros to cents looks safe to it.
- Class-based tasks (`class MyTask(Task)`) and `send_task("name")` calls aren't covered.
- Task names built at runtime are skipped.
- Callers are matched by function name, so two tasks with the same name can be mixed up, and callers in other
  repositories aren't seen.
- If your Celery app variable isn't `app`, `celery` or `celery_app`, pass `--app-name yourname`.

## Development

```bash
pip install -e ".[dev]"
pytest && ruff check . && mypy
```

MIT license.
