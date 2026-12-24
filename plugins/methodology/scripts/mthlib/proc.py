"""Subprocess helpers with uniform error reporting."""
from __future__ import annotations

import os
import signal
import subprocess
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from .errors import MthError

_TAIL_LINES = 15
_TAIL_BYTES = 4096
_POLL = 0.05
MAX_CHECK_OUTPUT = 10 * 1024 * 1024


class CommandTimeout(MthError):
    """A command did not finish within its timeout."""


def _tail(text: str) -> str:
    lines = text.strip().splitlines()
    return "\n".join(lines[-_TAIL_LINES:])


def run(args: list[str], cwd: Path | None = None, check: bool = True,
        input_text: str | None = None, timeout: float | None = None,
        env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    """Run a command capturing its output.

    Args:
        args: Command and arguments (never passed through a shell).
        cwd: Working directory.
        check: Raise on non-zero exit.
        input_text: Data sent to stdin.
        timeout: Seconds before the command is killed (None: no limit).
        env: Full environment of the command (None: inherited).

    Raises:
        MthError: The executable is missing, it timed out, or it failed and ``check`` is true.
    """
    try:
        proc = subprocess.run(args, cwd=cwd, input=input_text,
                              capture_output=True, text=True, timeout=timeout, env=env)
    except subprocess.TimeoutExpired as exc:
        raise CommandTimeout(f"'{' '.join(args)}' no respondió en {timeout} s.") from exc
    except FileNotFoundError as exc:
        raise MthError(f"No se encuentra el ejecutable '{args[0]}'.",
                       hint="Instálalo y comprueba el PATH.") from exc
    if check and proc.returncode != 0:
        raise MthError(f"Falló: {' '.join(args)}",
                       hint=_tail(proc.stderr or proc.stdout) or None)
    return proc


def run_shell(command: str, cwd: Path) -> int:
    """Run a repo-configured shell command, streaming its output.

    Returns:
        The exit code.
    """
    return subprocess.run(command, shell=True, cwd=cwd).returncode


def _signal_group(proc: subprocess.Popen) -> None:
    """Send SIGKILL to the process group of ``proc`` without waiting, so that a signal handler can call it."""
    if hasattr(os, "killpg"):
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass  # nothing left


def _kill_group(proc: subprocess.Popen) -> None:
    """Kill the check and whatever it left running in its process group."""
    _signal_group(proc)
    proc.kill()
    proc.wait()


@contextmanager
def _killed_with_us(proc: subprocess.Popen) -> Iterator[None]:
    """While the check runs, a signal that ends this process kills its group first: it has its own session."""
    names = [getattr(signal, n) for n in ("SIGTERM", "SIGHUP") if hasattr(signal, n)]
    if threading.current_thread() is not threading.main_thread():
        names = []  # only the main thread can install handlers

    def stop(signum: int, _frame: object) -> None:
        _signal_group(proc)
        signal.signal(signum, signal.SIG_DFL)
        os.kill(os.getpid(), signum)

    # an ignored signal (nohup) stays ignored
    previous = {n: signal.signal(n, stop) for n in names if signal.getsignal(n) is not signal.SIG_IGN}
    try:
        yield
    finally:
        for number, handler in previous.items():
            signal.signal(number, signal.SIG_DFL if handler is None else handler)


def run_check(command: str, cwd: Path, timeout: float, max_output: int = MAX_CHECK_OUTPUT) -> str | None:
    """Run a shell check; ``None`` when it ends with code 0, else why it did not.

    The output goes to a file, bounded by ``max_output``, and the whole process group is killed on every way
    out (end, timeout, too much output, interruption), so that nothing keeps running behind the caller.
    """
    with tempfile.TemporaryFile() as out:
        try:
            proc = subprocess.Popen(["sh", "-c", command], cwd=cwd, stdin=subprocess.DEVNULL, stdout=out,
                                    stderr=subprocess.STDOUT, start_new_session=True)
        except OSError as error:
            return f"no se pudo lanzar: {error}"
        deadline = time.monotonic() + timeout
        with _killed_with_us(proc):
            try:
                while proc.poll() is None:
                    if time.monotonic() > deadline:
                        return f"no terminó en {timeout} s"
                    if os.fstat(out.fileno()).st_size > max_output:
                        return f"escribió más de {max_output} bytes"
                    time.sleep(_POLL)
            finally:
                _kill_group(proc)
        if os.fstat(out.fileno()).st_size > max_output:  # a quick command ends between two polls
            return f"escribió más de {max_output} bytes"
        if proc.returncode == 0:
            return None
        out.seek(max(0, os.fstat(out.fileno()).st_size - _TAIL_BYTES))
        return f"terminó con código {proc.returncode}\n{_tail(out.read().decode('utf-8', 'replace'))}".rstrip()
