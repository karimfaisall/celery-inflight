# Rules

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

## When an error becomes a warning

An argument error becomes a warning only when the tool can read every caller in your repo and none of them sends a job
that would break. If it finds no caller, or one it can't read, the error stays. It follows `.delay()`,
`.apply_async()`, Django's `.delay_on_commit()` and `.apply_async_on_commit()`, signatures,
renamed imports, `send_task("name")`, `app.tasks["name"]` and beat schedules.

Use `--strict` to fail on warnings too. To accept one finding, add a comment above the function, or at the top of the class:
`# inflight: ignore[arg-removed]`.

Exit codes: `0` no errors, `1` problems found, `2` the check couldn't run.
