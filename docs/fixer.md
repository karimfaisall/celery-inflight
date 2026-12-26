# AI fixer

```bash
pip install "celery-inflight[ai] @ git+https://github.com/karimfaisall/celery-inflight@v0.1.0"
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
[`evals/run.py`](../evals/run.py) measures the fixer on 12 broken tasks.
