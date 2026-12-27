# Design

## The problem

A Celery job is a task name plus `args` and `kwargs`, stored in a broker. Nothing records which version of the code
wrote it. So every deploy is a compatibility question between two versions of a function, and no test suite asks it,
because a test suite only contains one version.

There are two directions:

| Written by | Run by | When | Level |
|---|---|---|---|
| old code | new workers | jobs waiting, delayed or retrying at deploy time | error |
| new code | old workers | while a rolling deploy is halfway | warning |

The first can't be avoided by deploying in a better order, so it fails the build. The second usually can.

## Decisions

**Simulate jobs instead of matching patterns.** The obvious design is a list of checks such as "was an argument
added?". It misses combinations, and it can't tell a crash from a value landing in the wrong place. Instead the tool
lists the shapes a job can have and binds each one with `inspect.Signature.bind`, which follows Python's own
argument rules. The rules only explain a failure that has already been found. Trying every subset of optional
arguments would grow exponentially, so it tries none, all, each one alone, and each one left out.

**Never import the code.** Importing a Django project in CI needs settings, a database URL and trust in the pull
request. Reading source with `ast` needs none of that and works on any commit in history. The price is that
decorators and task names built at runtime can't be resolved. Those cases are lowered to a warning or skipped, and
[the rules](rules.md) and the limits below spell them out.

**Lower a level only on proof.** Many signature changes are harmless because no caller uses the affected argument.
Blocking on all of them would get the tool switched off. An error is lowered only when every caller was found and
read, and none of them breaks. "No caller found" is not proof: the caller may be in another repository. An earlier
version treated it as proof and let real breaks through when a task was imported under another name.

**Most `Task` classes aren't tasks.** In the projects I scanned, `class X(Task)` is almost always a `base=` for
decorated functions. Reporting those would be noise, so a class only counts when it has a `run` method, isn't
`abstract`, and either inherits from Celery's `Task` or is passed to `register_task`.

**Compare with the merge base.** Changes that landed on `main` after you branched aren't yours and shouldn't fail
your build.

**The model proposes, plain code decides.** The fixer's answer goes through the same job simulation as everything
else. A model can write a wrong function, but it can't get one accepted that breaks a queued job. When old and new
jobs use the same position for different values, no function can serve both, so the tool says so and doesn't call the
model at all.

## Structure

```text
core/     decisions: tasks, job shapes, rules, comparison, callers. No I/O.
git.py    reads both versions
check.py  runs the whole check: git -> core -> report
output.py text, JSON, GitHub annotations, Markdown
fix/      the optional AI fixer
cli.py    arguments and exit codes
```

`core` imports nothing outside itself, and nothing in the check depends on the fixer.
[A test](../tests/test_architecture.py) enforces both. That is as far as the layering goes: there is one source of
code (git) and one queue (Celery), so there are no plugin interfaces for a second.

## What it can't catch

- **Task names built at runtime**, and class-based tasks whose `run` method comes from a parent in another file.
- **Callers it can't tell apart or see.** They are matched by name, so two tasks with the same function name can be
  mixed up. Callers in other repositories are invisible. If other services queue your tasks, use `--strict`.
- **An unusual app name.** If your Celery app variable isn't `app`, `celery` or `celery_app`, pass `--app-name`.
- **Meaning.** `amount` in euros becoming `amount` in cents has the same signature.
- **Return values.** A chain passes one task's result to the next. A changed result isn't checked.
- **Serialization.** An argument that changes from an ID to an object isn't checked.
- **What is really queued.** It knows what jobs could look like, not what is in your broker right now.
