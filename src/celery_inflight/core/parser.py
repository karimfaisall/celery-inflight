"""Read Celery tasks out of source text using only the ``ast`` module."""

from __future__ import annotations

import ast
import inspect
import re
from collections.abc import Collection, Iterator, Mapping
from pathlib import PurePosixPath

from .models import Task

DEFAULT_APP_NAMES = frozenset({"app", "celery", "celery_app"})
_IGNORE = re.compile(r"#\s*inflight:\s*ignore(?:\[([\w\-, ]+)\])?")
MAYBE_TASK = re.compile(r"\bshared_task\b|\bregister_task\b|\bTask\b|\.\s*task\b|\bcelery\s+import\b.*\btask\b")
_KIND = inspect._ParameterKind


class Default:
    """Marks 'this parameter has a default' without evaluating it."""

    def __init__(self, source: str) -> None:
        self.source = source

    def __repr__(self) -> str:
        return self.source


def module_name(path: str, package_dirs: Collection[str]) -> str:
    """Turn a file path into the dotted module Celery would see.

    Climbs while the directory is a package (has ``__init__.py``). Without packages it
    falls back to the whole path, minus a leading ``src/``.
    """
    p = PurePosixPath(path)
    parts = list(p.with_suffix("").parts)
    root = len(parts) - 1
    while root > 0 and "/".join(parts[:root]) in package_dirs:
        root -= 1
    if root == len(parts) - 1:
        root = 1 if len(parts) > 1 and parts[0] == "src" else 0
    parts = parts[root:]
    if len(parts) > 1 and parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def parse_tasks(
    source: str,
    path: str,
    module: str,
    app_names: Collection[str] = DEFAULT_APP_NAMES,
) -> list[Task]:
    """Return every task declared in ``source``. Raises SyntaxError if it doesn't parse."""
    tree = ast.parse(source, filename=path)
    aliases, apps = _celery_names(tree, app_names)
    lines = source.splitlines()
    found: dict[str, Task] = {}
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for deco in node.decorator_list:
            call = deco if isinstance(deco, ast.Call) else None
            target = call.func if call else deco
            if not _is_task_decorator(target, aliases, apps):
                continue
            keywords = {k.arg: k.value for k in call.keywords if k.arg} if call else {}
            name_node = keywords.get("name")
            explicit = isinstance(name_node, ast.Constant) and isinstance(name_node.value, str)
            name = name_node.value if explicit else f"{module}.{node.name}"  # type: ignore[union-attr]
            bind = keywords.get("bind")
            bound = isinstance(bind, ast.Constant) and bind.value is True
            found[name] = Task(
                name=name,
                func_name=node.name,
                path=path,
                line=node.lineno,
                signature=_signature(node.args, drop_first=bound),
                node=node,
                explicit_name=explicit,
                dynamic_name=name_node is not None and not explicit,
                wrappers=tuple(ast.unparse(d) for d in node.decorator_list if d is not deco),
                ignored=_ignored(lines, node),
            )
            break
    for task in _class_tasks(tree, path, module, apps, lines):
        found.setdefault(task.name, task)
    return list(found.values())


def _class_tasks(tree: ast.Module, path: str, module: str, apps: set[str], lines: list[str]) -> Iterator[Task]:
    """Tasks written as ``class Job(Task)`` with a ``run`` method.

    Most Task classes in real projects are only a ``base=`` for decorated functions. Those have no ``run``
    of their own, or are marked ``abstract``, so they are left out.
    """
    classes = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)}
    roots = {
        a.asname or a.name
        for n in ast.walk(tree)
        if isinstance(n, ast.ImportFrom) and (n.module or "").split(".")[0] == "celery"
        for a in n.names
        if a.name == "Task"
    }
    instances, registered = _instances(tree, classes)
    for cls in classes.values():
        family = _family(cls, classes)
        from_celery = any(_is_task_class(b, roots, apps) for c in family for b in c.bases)
        run = next((r for c in family if (r := _method(c, "run"))), None)
        abstract = _attribute(cls, "abstract")
        if not run or not (from_celery or cls.name in registered):
            continue
        if isinstance(abstract, ast.Constant) and abstract.value is True:
            continue
        name_node = next((n for c in family if (n := _attribute(c, "name"))), None)
        if isinstance(name_node, ast.Constant) and name_node.value is None:
            name_node = None  # Celery treats None as "work it out"
        explicit = isinstance(name_node, ast.Constant) and isinstance(name_node.value, str)
        static = any(last_name(d) == "staticmethod" for d in run.decorator_list)
        yield Task(
            name=name_node.value if explicit else f"{module}.{cls.name}",  # type: ignore[union-attr]
            func_name=cls.name,
            path=path,
            line=run.lineno if run in cls.body else cls.lineno,
            signature=_signature(run.args, drop_first=not static),
            node=run,
            explicit_name=explicit,
            dynamic_name=name_node is not None and not explicit,
            wrappers=tuple(ast.unparse(d) for d in run.decorator_list),
            ignored=_ignored(lines, cls) | _ignored(lines, run),
            is_class=True,
            instances=tuple(instances.get(cls.name, ())),
        )


def _instances(tree: ast.Module, classes: Collection[str]) -> tuple[dict[str, list[str]], set[str]]:
    """Find ``job = app.register_task(Job())``: variables per class, and the classes that are registered."""
    instances: dict[str, list[str]] = {}
    registered: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and last_name(node.func) == "register_task" and node.args:
            registered.add(_class_of(node.args[0]))
        elif isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
            value: ast.expr = node.value
            if last_name(node.value.func) == "register_task" and node.value.args:
                value = node.value.args[0]
            elif last_name(node.value.func) not in classes:
                continue
            names = [t.id for t in node.targets if isinstance(t, ast.Name)]
            instances.setdefault(_class_of(value), []).extend(names)
    # job = Job(), then app.register_task(job)
    registered |= {cls for cls, names in instances.items() if registered & set(names)}
    return instances, registered


def _class_of(node: ast.expr) -> str:
    return last_name(node.func if isinstance(node, ast.Call) else node)


def _family(cls: ast.ClassDef, classes: Mapping[str, ast.ClassDef]) -> list[ast.ClassDef]:
    """The class and the parents that are defined in the same file, nearest first."""
    family = [cls]
    for member in family:  # grows while we walk it
        parents = (classes.get(last_name(b)) for b in member.bases if isinstance(b, ast.Name))
        family += [p for p in parents if p and p not in family]
    return family


def _is_task_class(node: ast.expr, roots: set[str], apps: set[str]) -> bool:
    if isinstance(node, ast.Name):
        return node.id in roots
    return isinstance(node, ast.Attribute) and node.attr == "Task" and last_name(node.value) in apps | {"celery"}


def _method(cls: ast.ClassDef, name: str) -> ast.FunctionDef | ast.AsyncFunctionDef | None:
    methods = (n for n in cls.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)))
    return next((m for m in methods if m.name == name), None)


def _attribute(cls: ast.ClassDef, name: str) -> ast.expr | None:
    for node in cls.body:
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target]
        else:
            continue
        if any(isinstance(t, ast.Name) and t.id == name for t in targets):
            return node.value
    return None


def _celery_names(tree: ast.Module, app_names: Collection[str]) -> tuple[set[str], set[str]]:
    """Local names for the task decorator, and local names that look like a Celery app."""
    aliases: set[str] = set()
    apps = set(app_names)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            parts = (node.module or "").split(".")
            # "from celery import shared_task", or a project's own "from shop.celery import task"
            wanted = {"shared_task"} if parts[0] == "celery" else set()
            wanted |= {"task"} if parts[-1] == "celery" else set()
            aliases |= {a.asname or a.name for a in node.names if a.name in wanted}
        elif isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
            if last_name(node.value.func) == "Celery":
                apps |= {t.id for t in node.targets if isinstance(t, ast.Name)}
    return aliases, apps


def last_name(node: ast.expr) -> str:
    if isinstance(node, ast.Name):
        return node.id
    return node.attr if isinstance(node, ast.Attribute) else ""


def _is_task_decorator(node: ast.expr, aliases: set[str], apps: set[str]) -> bool:
    if isinstance(node, ast.Name):
        return node.id in aliases
    if not isinstance(node, ast.Attribute):
        return False
    base = last_name(node.value)
    return (node.attr == "shared_task" and base == "celery") or (node.attr == "task" and base in apps)


def _signature(args: ast.arguments, drop_first: bool) -> inspect.Signature:
    positional = [(a.arg, _KIND.POSITIONAL_ONLY) for a in args.posonlyargs]
    positional += [(a.arg, _KIND.POSITIONAL_OR_KEYWORD) for a in args.args]
    defaults: list[ast.expr | None] = [None] * (len(positional) - len(args.defaults))
    defaults += args.defaults
    pairs = list(zip(positional, defaults, strict=True))
    if drop_first and pairs:
        pairs = pairs[1:]

    def param(name: str, kind: inspect._ParameterKind, default: ast.expr | None) -> inspect.Parameter:
        value = inspect.Parameter.empty if default is None else Default(ast.unparse(default))
        return inspect.Parameter(name, kind, default=value)

    params = [param(name, kind, default) for (name, kind), default in pairs]
    if args.vararg:
        params.append(param(args.vararg.arg, _KIND.VAR_POSITIONAL, None))
    params += [param(a.arg, _KIND.KEYWORD_ONLY, d) for a, d in zip(args.kwonlyargs, args.kw_defaults, strict=True)]
    if args.kwarg:
        params.append(param(args.kwarg.arg, _KIND.VAR_KEYWORD, None))
    return inspect.Signature(params)


def _ignored(lines: list[str], node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef) -> frozenset[str]:
    first = min([node.lineno, *(d.lineno for d in node.decorator_list)])
    last = max(node.lineno, node.body[0].lineno - 1)
    rules: set[str] = set()
    for text in lines[max(first - 2, 0) : last]:
        if match := _IGNORE.search(text):
            rules |= {r.strip() for r in match[1].split(",")} if match[1] else {"*"}
    return frozenset(rules)
