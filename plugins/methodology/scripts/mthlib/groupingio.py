"""Reading git for the commit grouping aids (ADR-0036, SPEC-0035): what is pending and what each commit changed.

Everything here is read-only and bounded: each git call has a timeout, no optional lock is taken, a symbolic link is
counted as a link and never followed, and a file that is too big or unreadable is shown as such instead of read.
"""
from __future__ import annotations

from pathlib import Path

from . import grouping
from .config import Config
from .git import Git
from .grouping import CommitInfo, FileChange
from .proc import run

GIT_TIMEOUT = 30  # seconds
MAX_READ = 4 << 20  # bytes: a bigger untracked file is not read, it is shown as «binario o grande»
MAX_TEXT = 1 << 20  # bytes read of a pending test to find its ``verifies:`` labels


def _git(git: Git, *args: str) -> str:
    return run(["git", "--no-optional-locks", *args], cwd=git.root, timeout=GIT_TIMEOUT).stdout


def parse_numstat(raw: str) -> list[FileChange]:
    """Parse ``git ... --numstat -z`` (renames give ``\\t\\0old\\0new``; binary files count ``-``)."""
    tokens, i, out = raw.split("\0"), 0, []
    while i < len(tokens):
        parts = tokens[i].split("\t", 2)
        if len(parts) < 3:
            i += 1
            continue
        added, removed, path = parts
        if path == "":
            path, i = (tokens[i + 2] if i + 2 < len(tokens) else ""), i + 3
        else:
            i += 1
        binary = added == "-"
        out.append(FileChange(path, 0 if binary else int(added), 0 if binary else int(removed), binary))
    return [c for c in out if c.path]


def _line_count(path: Path) -> tuple[int, bool]:
    """``(lines, binary_or_big)`` of an untracked file; a link counts as one line and its target is never read."""
    try:
        if path.is_symlink():
            return 1, False
        if path.stat().st_size > MAX_READ:
            return 0, True
        data = path.read_bytes()
    except OSError:
        return 0, True
    if b"\0" in data[:8000]:
        return 0, True
    return data.count(b"\n") + (0 if data.endswith(b"\n") or not data else 1), False


def pending(git: Git) -> list[FileChange]:
    """What differs from HEAD (or from the empty tree before the first commit): staged, unstaged and untracked files."""
    base = "HEAD" if git.ok("rev-parse", "--verify", "--quiet", "HEAD") else _git(git, "hash-object", "-t", "tree", "/dev/null").strip()
    found = {c.path: c for c in parse_numstat(_git(git, "diff", "--numstat", "-z", "-M", base))}
    entries, i = _git(git, "status", "--porcelain=v1", "-z", "--untracked-files=all").split("\0"), 0
    while i < len(entries):
        entry, i = entries[i], i + 1
        if len(entry) < 4:
            continue
        code, path = entry[:2], entry[3:]
        if "R" in code or "C" in code:  # the next token is the origin path, not an entry
            i += 1
        elif code == "??" and path not in found:
            lines, binary = _line_count(git.root / path)
            found[path] = FileChange(path, lines, 0, binary)
    return sorted(found.values(), key=lambda c: c.path)


def _head_of(path: Path) -> str:
    """The first bytes of a pending test, for its ``verifies:`` labels; a link or an unreadable file gives nothing."""
    try:
        if path.is_symlink() or not path.is_file():
            return ""
        with path.open("rb") as fh:
            return fh.read(MAX_TEXT).decode("utf-8", errors="replace")
    except OSError:
        return ""


def show_groups(git: Git, cfg: Config) -> list[str]:
    """Lines of ``mth commit --groups``: a proposal for the pending changes. It changes nothing."""
    changes = pending(git)
    texts = {c.path: _head_of(git.root / c.path) for c in changes
             if grouping.categorize(c.path, cfg) == grouping.TESTS and not c.binary}
    return grouping.render(grouping.propose(changes, cfg, texts))


def commit_infos(git: Git, found: list[tuple[str, str]]) -> list[CommitInfo]:
    """Files and line counts of the ``(sha, message)`` commits, oldest first as given."""
    infos = []
    for sha, message in found:
        raw = _git(git, "show", "--numstat", "-z", "-M", "--format=", sha)
        infos.append(CommitInfo(sha, message.splitlines()[0] if message else "", tuple(parse_numstat(raw))))
    return infos
