"""Read file versions out of git without touching the working tree."""

from __future__ import annotations

import subprocess
from pathlib import Path


class GitError(RuntimeError):
    pass


class Repo:
    def __init__(self, path: str | Path = ".") -> None:
        self.root = Path(path)
        self.root = Path(self.run("rev-parse", "--show-toplevel").strip())
        self._batch: subprocess.Popen[bytes] | None = None

    def run(self, *args: str) -> str:
        try:
            out = subprocess.run(["git", "-C", str(self.root), *args], capture_output=True, check=False)
        except FileNotFoundError as exc:
            raise GitError("git is not installed") from exc
        if out.returncode:
            raise GitError(out.stderr.decode(errors="replace").strip() or f"git {args[0]} failed")
        return out.stdout.decode(errors="surrogateescape")

    def commit(self, ref: str) -> str:
        try:
            return self.run("rev-parse", "--verify", "--quiet", "--end-of-options", f"{ref}^{{commit}}").strip()
        except GitError as exc:
            raise GitError(f"can't find '{ref}' (in CI, check out with full history)") from exc

    def merge_base(self, a: str, b: str) -> str:
        try:
            return self.run("merge-base", a, b).strip()
        except GitError as exc:
            raise GitError("the two versions share no history (in CI, check out with full history)") from exc

    def changed(self, base: str, head: str | None) -> list[str]:
        """Python files that differ. ``head=None`` means the working tree, new files included."""
        refs = [base] if head is None else [base, head]
        out = self.run("diff", "--name-only", "--no-renames", "-z", *refs, "--", "*.py")
        if head is None:
            out += self.run("ls-files", "--others", "--exclude-standard", "-z", "--", "*.py")
        return sorted({p for p in out.split("\0") if p})

    def package_dirs(self, ref: str | None) -> set[str]:
        """Directories that contain an ``__init__.py``."""
        if ref is None:
            out = self.run("ls-files", "--cached", "--others", "--exclude-standard", "-z", "--", "*__init__.py")
        else:
            out = self.run("ls-tree", "-r", "--name-only", "-z", ref)
        return {p.rpartition("/")[0] for p in out.split("\0") if p.rpartition("/")[2] == "__init__.py"} - {""}

    def read(self, ref: str | None, path: str) -> str | None:
        """File text at a commit, or on disk when ``ref`` is None. None if it isn't there."""
        if ref is None:
            file = self.root / path
            return file.read_bytes().decode("utf-8-sig", errors="replace") if file.is_file() else None
        if self._batch is None:
            self._batch = subprocess.Popen(
                ["git", "-C", str(self.root), "cat-file", "--batch"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
        if "\n" in path:
            return None
        stdin, stdout = self._batch.stdin, self._batch.stdout
        assert stdin and stdout
        stdin.write(f"{ref}:{path}\n".encode(errors="surrogateescape"))
        stdin.flush()
        header = stdout.readline().split()
        if not header or header[-1] == b"missing":
            return None
        data = stdout.read(int(header[-1]) + 1)[:-1]
        return data.decode("utf-8-sig", errors="replace") if header[-2] == b"blob" else None

    def files_containing(self, ref: str, *words: str) -> list[str]:
        """Python files at ``ref`` that contain any of ``words``."""
        command = ["git", "-C", str(self.root), "grep", "-lzwF"]
        command += [part for word in words for part in ("-e", word)] + [ref, "--", "*.py"]
        out = subprocess.run(command, capture_output=True, check=False)
        if out.returncode > 1:  # 1 only means "no matches"
            raise GitError(out.stderr.decode(errors="replace").strip())
        names = out.stdout.decode(errors="surrogateescape").split("\0")
        return [n.removeprefix(f"{ref}:") for n in names if n]

    def close(self) -> None:
        if self._batch:
            assert self._batch.stdin and self._batch.stdout
            self._batch.stdin.close()
            self._batch.stdout.close()
            self._batch.wait()
            self._batch = None

    def __enter__(self) -> Repo:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
