"""Thin git wrapper. Every call goes through :func:`proc.run` (no shell)."""
from __future__ import annotations

import shutil
import os
import re
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from .errors import MthError
from .proc import run


@contextmanager
def _message_file(message: str) -> Iterator[str]:
    """Path of a temporary file holding ``message``, so that any text is safe to hand to git; removed afterwards."""
    fh = tempfile.NamedTemporaryFile("w", delete=False, encoding="utf-8")
    try:
        with fh:
            fh.write(message)
        yield fh.name
    finally:
        Path(fh.name).unlink(missing_ok=True)

REMOTE_TIMEOUT = 300  # seconds for a fetch or a push


class Git:
    """Git operations rooted at a working tree.

    Args:
        root: Top-level directory of the working tree.
        remote: Name of the remote used for integration.
    """

    def __init__(self, root: Path, remote: str = "origin") -> None:
        self.root = root
        self.remote = remote

    @classmethod
    def discover(cls, start: Path) -> "Git":
        """Locate the repository containing ``start``.

        Raises:
            MthError: ``start`` is not inside a git working tree.
        """
        proc = run(["git", "rev-parse", "--show-toplevel"], cwd=start, check=False)
        if proc.returncode != 0:
            raise MthError("No estás dentro de un repositorio git.")
        return cls(Path(proc.stdout.strip()))

    # -- primitives ---------------------------------------------------------
    def out(self, *args: str) -> str:
        return run(["git", *args], cwd=self.root).stdout.strip()

    def ok(self, *args: str) -> bool:
        return run(["git", *args], cwd=self.root, check=False).returncode == 0

    def try_run(self, *args: str, timeout: float | None = None):
        return run(["git", *args], cwd=self.root, check=False, timeout=timeout)

    # -- queries ------------------------------------------------------------
    def git_dir(self) -> Path:
        return Path(run(["git", "rev-parse", "--absolute-git-dir"], cwd=self.root, timeout=30).stdout.strip())

    def common_dir(self) -> Path:
        """Directory shared by every worktree of the repository (``--git-common-dir``)."""
        return Path(self.out("rev-parse", "--path-format=absolute", "--git-common-dir"))

    def hooks_dir(self) -> Path:
        path = Path(self.out("rev-parse", "--git-path", "hooks"))
        return path if path.is_absolute() else self.root / path

    def current_branch(self) -> str:
        proc = self.try_run("symbolic-ref", "--quiet", "--short", "HEAD")
        if proc.returncode != 0:
            raise MthError("HEAD está desacoplado (detached).", hint="Cambia a una rama.")
        return proc.stdout.strip()

    def is_clean(self) -> bool:
        return self.out("status", "--porcelain") == ""

    def ahead_count(self, base: str) -> int:
        """Commits on HEAD that ``base`` does not have."""
        return int(self.out("rev-list", "--count", f"{base}..HEAD").strip())

    def parents(self, ref: str) -> list[str]:
        """Parent commits of ``ref``, first parent first."""
        return self.out("rev-list", "--parents", "-n", "1", ref).split()[1:]

    def merge_no_ff(self, source: str, message: str):
        """``git merge --no-ff`` of ``source`` with ``message``; the finished process, whatever its result.

        The hooks are skipped: mth built and validated the message and every gate already ran.
        """
        with _message_file(message) as path:
            return self.try_run("merge", "--no-ff", "--no-verify", "--cleanup=whitespace", "-F", path, source)

    def merged_tree(self, ours: str, theirs: str) -> str | None:
        """Tree of the automatic merge of two commits; ``None`` if they conflict or git cannot tell (< 2.38)."""
        proc = self.try_run("merge-tree", "--write-tree", ours, theirs)
        return proc.stdout.split()[0] if proc.returncode == 0 else None

    def message_of(self, ref: str) -> str:
        """Full message of the commit ``ref``."""
        return self.out("log", "-1", "--format=%B", ref)

    def commit_message(self, message: str) -> None:
        """Commit the staged changes with ``message``."""
        with _message_file(message) as path:
            self.out("commit", "-F", path)

    def require_clean(self) -> None:
        if not self.is_clean():
            raise MthError("El árbol de trabajo tiene cambios sin confirmar.",
                           hint="Haz commit (skill mth-commit) o descarta los cambios.")

    def has_staged(self) -> bool:
        return not self.ok("diff", "--cached", "--quiet")

    def has_remote(self) -> bool:
        return self.remote in self.out("remote").split()

    def raw_diff(self, base: str, timeout: float = 30, tree: str | None = None) -> str:
        """``git diff --raw`` of what ``HEAD``, or ``tree``, contributes over ``base``: paths, modes and blobs of both sides.

        Raises:
            MthError: Git fails or does not answer within ``timeout`` seconds.
        """
        return run(["git", "--no-optional-locks", "diff", "--raw", "-z", "--no-abbrev", "--no-renames", "--no-ext-diff",
                    *self._contribution(base, tree)], cwd=self.root, timeout=timeout).stdout

    def _contribution(self, base: str, tree: str | None) -> list[str]:
        """Diff arguments from the merge-base with ``base`` to ``HEAD``, or to a tree not committed yet."""
        return [f"{base}...HEAD"] if tree is None else [self.merge_base(base), tree]

    def worktree_tree(self, leave_out: str, timeout: float) -> str:
        """Tree of the working directory, untracked files that are not ignored included, over a temporary index.

        Args:
            leave_out: Directory kept as ``HEAD`` has it, whatever is in it.
            timeout: Seconds per git call.

        Raises:
            MthError: Git fails or does not answer in time.
        """
        directory = self.git_dir()
        try:
            return self._tree_over_copy(directory, leave_out, timeout)
        except OSError as error:
            raise MthError(f"No se puede calcular el árbol de trabajo: {error}.",
                           hint="Comprueba permisos y espacio en .git/.") from error

    def _tree_over_copy(self, directory: Path, leave_out: str, timeout: float) -> str:
        with tempfile.TemporaryDirectory(dir=directory) as scratch:
            index = Path(scratch) / "index"
            if (directory / "index").is_file():
                shutil.copy2(directory / "index", index)  # keeps what was added by force and spares rehashing
            env = {**os.environ, "GIT_INDEX_FILE": str(index)}

            def git(*args: str) -> str:
                return run(["git", *args], cwd=self.root, timeout=timeout, env=env).stdout

            # an "assume unchanged" mark would hide an edit that the tests do run
            hidden = [line[2:] for line in git("ls-files", "-v", "-z").split("\0") if line[:1].islower()]
            if hidden:
                git("update-index", "--no-assume-unchanged", "--", *hidden)
            git("add", "-A")
            git("reset", "-q", "HEAD", "--", leave_out)
            return git("write-tree").strip()

    def dangling_commit(self, tree: str) -> str:
        """A commit of ``tree`` on top of ``HEAD`` that no ref points to, to scan what is not committed yet.

        Raises:
            MthError: Git fails or does not answer in time.
        """
        return run(["git", "commit-tree", tree, "-p", "HEAD", "-m", "mth ready"], cwd=self.root, timeout=30).stdout.strip()

    def remote_ref(self, branch: str) -> str:
        return f"refs/remotes/{self.remote}/{branch}"

    def remote_has(self, branch: str) -> bool:
        return self.ok("rev-parse", "--verify", "--quiet", self.remote_ref(branch))

    def local_has(self, branch: str) -> bool:
        return self.ok("rev-parse", "--verify", "--quiet", f"refs/heads/{branch}")

    def remote_branches(self) -> list[str]:
        refs = self.out("for-each-ref", "--format=%(refname)", f"refs/remotes/{self.remote}/")
        prefix = f"refs/remotes/{self.remote}/"
        return [r[len(prefix):] for r in refs.splitlines() if r and not r.endswith("/HEAD")]

    def sha(self, ref: str) -> str:
        return self.out("rev-parse", ref)

    def is_ancestor(self, ancestor: str, descendant: str) -> bool:
        return self.ok("merge-base", "--is-ancestor", ancestor, descendant)

    def commits(self, rev_range: str, exclude: list[str] | None = None) -> list[tuple[str, str]]:
        """Non-merge commits in ``rev_range`` as ``(sha, message)``, oldest first.

        Args:
            rev_range: Revision range (``base..head``).
            exclude: Refs whose history is left out (external code such as upstream).
        """
        raw = self.out("log", "--reverse", "--no-merges", "--format=%H%x00%B%x1e", rev_range,
                       *[f"^{ref}" for ref in exclude or []])
        result = []
        for chunk in raw.split("\x1e"):
            chunk = chunk.strip("\n")
            if chunk:
                sha, _, message = chunk.partition("\x00")
                result.append((sha.strip(), message.strip()))
        return result

    def latest_version(self, prefix: str = "v") -> tuple[int, int, int]:
        """Highest ``<prefix>X.Y.Z`` tag, or ``(0, 0, 0)`` when none exists.

        Tags with another prefix (for example, those fetched from upstream) are ignored.
        """
        tag_re = re.compile(rf"^{re.escape(prefix)}(\d+)\.(\d+)\.(\d+)$")
        versions = [tuple(int(x) for x in m.groups())
                    for t in self.out("tag", "--list", f"{prefix}*").split()
                    if (m := tag_re.match(t))]
        return max(versions, default=(0, 0, 0))

    def changed_files(self, base: str, tree: str | None = None) -> list[str]:
        """Files changed on ``HEAD``, or in ``tree``, since the merge-base with ``base``."""
        return [f for f in self.out("diff", "--name-only", *self._contribution(base, tree)).splitlines() if f]

    def worktree_changes(self) -> set[str]:
        """Files that differ from HEAD: modified, deleted, renamed (both paths) and new not ignored."""
        raw = run(["git", "status", "--porcelain=v1", "-z", "--untracked-files=all"], cwd=self.root).stdout
        entries = raw.split("\0")
        changed: set[str] = set()
        i = 0
        while i < len(entries):
            entry = entries[i]
            i += 1
            if len(entry) < 4:
                continue
            status, path = entry[:2], entry[3:]
            changed.add(path)
            if "R" in status or "C" in status:  # the next entry is the original path
                if i < len(entries) and entries[i]:
                    changed.add(entries[i])
                i += 1
        return changed

    def remote_url(self) -> str | None:
        """The URL configured for the remote, as written (no ``insteadOf`` rewriting); None without remote."""
        proc = self.try_run("config", "--get", f"remote.{self.remote}.url")
        return proc.stdout.strip() or None if proc.returncode == 0 else None

    def github_repo(self) -> str | None:
        """``owner/repo`` of the remote when it is hosted on GitHub, else None."""
        proc = self.try_run("remote", "get-url", self.remote)
        m = re.search(r"github\.com[:/]([\w.-]+)/([\w.-]+?)(?:\.git)?/?$", proc.stdout.strip())
        return f"{m.group(1)}/{m.group(2)}" if proc.returncode == 0 and m else None

    def count(self, rev_range: str) -> int:
        return int(self.out("rev-list", "--count", rev_range) or 0)

    def tag_exists(self, tag: str) -> bool:
        return self.ok("rev-parse", "--verify", "--quiet", f"refs/tags/{tag}")

    def unchanged_since(self, rev: str) -> set[str]:
        """Files of ``rev`` whose working-tree content is identical to that commit.

        Raises:
            MthError: ``rev`` is not a commit of this repository.
        """
        if not self.ok("cat-file", "-e", f"{rev}^{{commit}}"):
            raise MthError(f"No existe el commit {rev} de trace.legacy_base.",
                           hint="Trae la historia completa (git fetch --unshallow) o corrige trace.legacy_base.")
        in_base = set(self.out("ls-tree", "-r", "--name-only", "-z", rev).split("\0"))
        changed = set(self.out("diff", "--name-only", "-z", rev).split("\0"))
        return {f for f in in_base - changed if f}

    def files(self) -> list[str]:
        """Tracked and untracked-but-not-ignored files (POSIX relative paths)."""
        raw = run(["git", "ls-files", "-co", "--exclude-standard", "-z"], cwd=self.root).stdout
        return sorted({f for f in raw.split("\0") if f and (self.root / f).is_file()})

    def merge_base(self, ref: str) -> str:
        """Common ancestor of HEAD and ``ref``.

        Raises:
            MthError: ``ref`` does not exist or shares no history with HEAD.
        """
        proc = run(["git", "merge-base", "HEAD", ref], cwd=self.root, check=False, timeout=30)
        if proc.returncode != 0 or not proc.stdout.strip():
            raise MthError(f"No se puede calcular el punto de partida de la rama respecto a {ref}.",
                           hint=f"Trae la rama (`git fetch {self.remote}`) y vuelve a intentarlo.")
        return proc.stdout.strip()

    def blob_chunks(self, rev: str, path: str, size: int = 1 << 20):
        """Yield the bytes of ``path`` at ``rev`` in chunks (nothing if the file did not exist there).

        Raises:
            MthError: Git cannot list or read the object, so a missing file is never confused with an unreadable one.
        """
        listed = self.try_run("ls-tree", "--name-only", "-z", rev, "--", path)
        if listed.returncode != 0:
            raise MthError(f"No se puede leer {path} en {rev[:7]}.", hint=(listed.stderr or "").strip() or None)
        if not listed.stdout.strip("\0"):
            return
        with subprocess.Popen(["git", "cat-file", "blob", f"{rev}:{path}"], cwd=self.root,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
            while chunk := proc.stdout.read(size):
                yield chunk
            err = proc.stderr.read().decode("utf-8", "replace").strip()
            if proc.wait() != 0:
                raise MthError(f"No se puede leer {path} en {rev[:7]}.", hint=err or None)

    def renamed_from(self, base: str) -> dict[str, str]:
        """Renames and copies detected between ``base`` and the working tree, as ``{new: old}``."""
        tokens = self.out("diff", "-M", "--name-status", "-z", base).split("\0")
        out, i = {}, 0
        while i < len(tokens) and tokens[i]:
            status = tokens[i]
            if status[0] in "RC" and i + 2 < len(tokens):
                out[tokens[i + 2]] = tokens[i + 1]
                i += 3
            else:
                i += 2
        return out

    def binary_by_attributes(self, paths: list[str]) -> set[str]:
        """Paths that ``.gitattributes`` marks as binary for diffs (``-diff`` or ``binary``)."""
        if not paths:
            return set()
        raw = run(["git", "check-attr", "-z", "--stdin", "diff"], cwd=self.root,
                  input_text="\0".join(paths) + "\0").stdout.split("\0")
        return {raw[i] for i in range(0, len(raw) - 2, 3) if raw[i + 2] == "unset"}

    # -- mutations ----------------------------------------------------------
    def _remote_command(self, *args: str) -> None:
        """A git call that talks to the remote, with a time limit.

        Raises:
            MthError: It fails or does not answer in time (``CommandTimeout``).
        """
        run(["git", *args], cwd=self.root, timeout=REMOTE_TIMEOUT)

    def fetch(self) -> None:
        if not self.has_remote():
            raise MthError(f"El repositorio no tiene el remoto '{self.remote}'.")
        self._remote_command("fetch", "--prune", "--tags", self.remote)

    def checkout_synced(self, branch: str) -> None:
        """Check out ``branch`` and fast-forward it to its remote counterpart."""
        if self.local_has(branch):
            self.out("checkout", branch)
            proc = self.try_run("merge", "--ff-only", self.remote_ref(branch))
            if proc.returncode != 0:
                raise MthError(f"La rama local '{branch}' ha divergido de {self.remote}/{branch}.",
                               hint="Revisa los commits locales: nunca se reescribe historia compartida.")
        else:
            self.out("checkout", "-b", branch, "--track", f"{self.remote}/{branch}")

    def push(self, branch: str) -> None:
        self._remote_command("push", "-u", self.remote, branch)

    def delete_branch(self, branch: str) -> None:
        """Delete ``branch`` locally and on the remote. Its commits survive in merges."""
        if self.remote_has(branch):
            self._remote_command("push", self.remote, "--delete", branch)
        if self.local_has(branch):
            self.out("branch", "-D", branch)
