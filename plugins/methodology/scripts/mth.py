#!/usr/bin/env python3
"""Entry point of the claude-methodology CLI (``mth``)."""
import os
import sys

if sys.version_info < (3, 11):  # tomllib is required (fail-fast).
    if os.environ.get("MTH_CACHED_INTERPRETER"):  # ADR-0028: the launcher cache points at an interpreter that is now older
        env = {k: v for k, v in os.environ.items() if k != "MTH_CACHED_INTERPRETER"}
        env["MTH_NO_CACHE"] = "1"  # the launcher removes the stale cache and searches again
        try:
            os.execve("/bin/sh", ["sh", os.path.join(os.path.dirname(os.path.abspath(__file__)), "mth"), *sys.argv[1:]], env)
        except OSError:
            pass
    sys.stderr.write("✗ claude-methodology requiere Python >= 3.11.\n")
    sys.exit(1)
os.environ.pop("MTH_CACHED_INTERPRETER", None)  # the marker is for this check only: do not hand it to child processes

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

if sys.argv[1:2] == ["agent-guard"]:  # SPEC-0012: runs on every subagent tool call; skip the CLI imports
    from mthlib.agent_guard import main as agent_guard_main
    sys.exit(agent_guard_main(sys.stdin.read()))

if len(sys.argv) == 3 and sys.argv[1] == "check-msg":  # commit-msg hook: runs on every commit
    from mthlib.commitcheck import check_file
    from mthlib.errors import run_guarded
    sys.exit(run_guarded(lambda: check_file(sys.argv[2])))

if sys.argv[1:2] == ["session"]:  # SessionStart hook: every session pays for the CLI imports otherwise
    from mthlib.session import main as session_main
    sys.exit(session_main())

if sys.argv[1:2] == ["guard"]:  # SPEC-0007: runs on every Bash call; skip the CLI imports
    from mthlib.guard import main as guard_main
    sys.exit(guard_main(sys.stdin.read()))

from mthlib.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
