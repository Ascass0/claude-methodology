#!/usr/bin/env python3
"""Informative benchmark of mth: start-up latency, peak memory and the context it injects into the model.

Standard library only, outside the test suite (timings are not deterministic). The method of the context
figures is the one of SPEC-0018: characters / 4 as the estimate of tokens.

    python3 bench/mth_bench.py --runs 20 --json > before.json
    python3 bench/mth_bench.py --compare before.json after.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "methodology"
SCRIPTS = PLUGIN / "scripts"
LAUNCHER = SCRIPTS / "mth"
ENTRY = SCRIPTS / "mth.py"
CANDIDATES = ("python3.14", "python3.13", "python3.12", "python3.11", "python3")
def guard_event(command: str) -> str:
    return json.dumps({"tool_name": "Bash", "tool_input": {"command": command}})


GUARD_EVENT = guard_event("ls")
COMMIT_MESSAGE = "chore(bench): measure start-up\n\nA message that passes the commit-msg check.\n\nRefs: n/a\n"
TOKEN_CHARS = 4
RSS_RUNS = 3  # memory is read in separate runs under /usr/bin/time, so that the latency runs are not wrapped
HAVE_TIME = os.access("/usr/bin/time", os.X_OK)


# -- cases --------------------------------------------------------------------
@dataclass(frozen=True)
class Case:
    name: str
    argv: tuple[str, ...]
    cwd: Path
    stdin: str = ""
    control: bool = False  # measured for reference, not a target


@dataclass
class Result:
    name: str
    runs: int
    seconds: list[float] = field(default_factory=list)
    rss_kb: list[int] = field(default_factory=list)
    outputs: set[str] = field(default_factory=set)
    returncode: int = 0
    last_stdout: str = ""


def python311() -> str:
    """The interpreter the launcher would pick: the first Python >= 3.11."""
    for name in (os.environ.get("MTH_PYTHON", ""), *CANDIDATES):
        path = shutil.which(name) if name else None
        if path and subprocess.run([path, "-c", "import sys; sys.exit(sys.version_info < (3, 11))"],
                                   capture_output=True).returncode == 0:
            return path
    sys.exit("✗ mth_bench necesita un Python >= 3.11 para medir mth.")


def cases(repo: Path, bare: Path, message: Path) -> list[Case]:
    py = python311()
    sh = ("sh", str(LAUNCHER))
    direct = (py, str(ENTRY))
    return [
        Case("version-sh", (*sh, "--version"), repo),
        Case("version-py", (*direct, "--version"), repo),
        Case("status-sh", (*sh, "status"), repo),
        Case("status-py", (*direct, "status"), repo),
        Case("session-sh", (*sh, "session"), repo),
        Case("session-py", (*direct, "session"), repo),
        Case("session-unadopted-sh", (*sh, "session"), bare),
        Case("trace-sh", (*sh, "trace"), repo),
        Case("trace-py", (*direct, "trace"), repo),
        Case("commit-msg-sh", (*sh, "check-msg", str(message)), repo),
        Case("commit-msg-py", (*direct, "check-msg", str(message)), repo),
        Case("guard-sh", (*sh, "guard"), repo, stdin=GUARD_EVENT, control=True),
        Case("guard-py", (*direct, "guard"), repo, stdin=GUARD_EVENT, control=True),
        Case("guard-git-read-sh", (*sh, "guard"), repo, stdin=guard_event("git status"), control=True),
        Case("guard-git-write-sh", (*sh, "guard"), repo, stdin=guard_event("git push origin feat/x"), control=True),
        Case("plan-list-sh", (*sh, "plan", "list"), repo),
        Case("agents-list-sh", (*sh, "agents", "list"), repo),
        Case("models-sh", (*sh, "models"), repo),
        Case("review-status-sh", (*sh, "review", "status"), repo),
    ]


# -- measurement --------------------------------------------------------------
def run_once(case: Case, env: dict[str, str], scratch: Path) -> tuple[float, int, int, bytes, bytes]:
    """One run: wall seconds, peak RSS of that child in KiB, exit code, stdout and stderr.

    The child is reaped with ``wait4`` so that the rusage is its own, not the maximum over all children.
    """
    files = {name: scratch / name for name in ("stdin", "stdout", "stderr")}
    files["stdin"].write_text(case.stdin, encoding="utf-8")
    with files["stdin"].open("rb") as fin, files["stdout"].open("wb") as fout, files["stderr"].open("wb") as ferr:
        start = time.perf_counter()
        proc = subprocess.Popen(case.argv, cwd=case.cwd, env=env, stdin=fin, stdout=fout, stderr=ferr)
        _, status, usage = os.wait4(proc.pid, 0)
        seconds = time.perf_counter() - start
    proc.returncode = os.waitstatus_to_exitcode(status)  # already reaped: keep Popen from waiting again
    return seconds, usage.ru_maxrss, proc.returncode, files["stdout"].read_bytes(), files["stderr"].read_bytes()


def peak_rss_kb(case: Case, env: dict[str, str], scratch: Path) -> int:
    """Peak RSS of one run, from GNU ``time``: a small parent, so the figure is the command's own.

    ``ru_maxrss`` read by this process is inflated: the child inherits this process's RSS at ``fork``/``exec``.
    """
    report = scratch / "time"
    subprocess.run(["/usr/bin/time", "-f", "%M", "-o", str(report), *case.argv], cwd=case.cwd, env=env,
                   input=case.stdin.encode(), capture_output=True, check=False)
    return int(report.read_text(encoding="utf-8").strip().splitlines()[-1])


def measure(case: Case, runs: int, warmup: int, env: dict[str, str], scratch: Path, capture: Path | None) -> Result:
    result = Result(case.name, runs)
    for i in range(warmup + runs):
        seconds, rss, code, out, err = run_once(case, env, scratch)
        if i < warmup:
            continue
        result.seconds.append(seconds)
        if not HAVE_TIME:
            result.rss_kb.append(rss)  # inflated by this process's own RSS: flagged in the report
        result.returncode = code
        result.outputs.add(hashlib.sha256(out + b"\0" + err + b"\0" + str(code).encode()).hexdigest()[:16])
        result.last_stdout = out.decode("utf-8", "replace")
        if capture and i == warmup:
            (capture / f"{case.name}.stdout").write_bytes(out)
            (capture / f"{case.name}.stderr").write_bytes(err)
            (capture / f"{case.name}.rc").write_text(f"{code}\n", encoding="utf-8")
    if HAVE_TIME:
        result.rss_kb = [peak_rss_kb(case, env, scratch) for _ in range(RSS_RUNS)]
    return result


# -- statistics ---------------------------------------------------------------
def summary(values: list[float]) -> dict[str, float]:
    q = statistics.quantiles(values, n=4, method="inclusive")
    d = statistics.quantiles(values, n=10, method="inclusive")
    return {"median": statistics.median(values), "p10": d[0], "p90": d[-1], "min": min(values),
            "max": max(values), "iqr": q[2] - q[0]}


# -- context ------------------------------------------------------------------
def description(path: Path) -> str:
    """Same reading as tests/test_context_size.py, so that the figures match."""
    m = re.search(r"^description:\s*(.*)$", path.read_text(encoding="utf-8"), re.M)
    return m.group(1).strip().strip('"') if m else ""


def piece(text: str) -> dict[str, int]:
    return {"chars": len(text), "bytes": len(text.encode("utf-8")), "tokens": round(len(text) / TOKEN_CHARS)}


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def context_report(outputs: dict[str, str]) -> dict[str, dict[str, dict[str, int]]]:
    skills = sorted(PLUGIN.glob("skills/*/SKILL.md"))
    agents = sorted([*PLUGIN.glob("agents/*.md"), *PLUGIN.glob("catalog/*/agent.md.tmpl")])
    always = {
        "session-output": outputs.get("session-sh", ""),
        "core.md": read(PLUGIN / "context/core.md"),
        "claude-block.md": read(PLUGIN / "templates/claude-block.md"),
        "skills-descriptions": "".join(description(f) for f in skills),
        "agents-descriptions": "".join(description(f) for f in agents),
    }
    on_demand = {
        "unadopted.md": read(PLUGIN / "context/unadopted.md"),
        "PRINCIPLES.md": read(PLUGIN / "PRINCIPLES.md"),
        "skills-bodies": "".join(read(f) for f in skills),
        "agents-bodies": "".join(read(f) for f in agents),
        **{f"output:{name}": text for name, text in outputs.items() if name != "session-sh"},
    }
    return {"always_loaded": {k: piece(v) for k, v in always.items()},
            "on_demand": {k: piece(v) for k, v in on_demand.items()}}


# -- reporting ----------------------------------------------------------------
def table(report: dict) -> str:
    rows = [f"{'case':24} {'median':>8} {'p10':>8} {'p90':>8} {'iqr':>7} {'rssMB':>7}  stable"]
    for name, r in report["latency"].items():
        s = r["seconds"]
        rows.append(f"{name:24} {s['median'] * 1000:7.1f}m {s['p10'] * 1000:7.1f}m {s['p90'] * 1000:7.1f}m "
                    f"{s['iqr'] * 1000:6.1f}m {r['rss_kb']['median'] / 1024:7.1f}  {'yes' if r['stable'] else 'NO'}")
    rows += ["", f"{'context piece':28} {'chars':>8} {'bytes':>8} {'~tokens':>8}"]
    for group, label in (("always_loaded", "always loaded"), ("on_demand", "on demand")):
        rows.append(f"-- {label}")
        for name, p in report["context"][group].items():
            rows.append(f"{name:28} {p['chars']:8} {p['bytes']:8} {p['tokens']:8}")
    return "\n".join(rows)


def compare(before: dict, after: dict) -> str:
    rows = [f"{'case':24} {'before':>8} {'after':>8} {'delta':>8}  vs IQR(before)"]
    for name, b in before["latency"].items():
        a = after["latency"].get(name)
        if not a:
            continue
        delta = a["seconds"]["median"] - b["seconds"]["median"]
        verdict = "improves" if -delta > b["seconds"]["iqr"] else "worsens" if delta > b["seconds"]["iqr"] else "within noise"
        rows.append(f"{name:24} {b['seconds']['median'] * 1000:7.1f}m {a['seconds']['median'] * 1000:7.1f}m "
                    f"{delta * 1000:+7.1f}m  {verdict}")
    rows += ["", f"{'context piece':28} {'before':>8} {'after':>8} {'delta':>8}  (~tokens)"]
    for group in ("always_loaded", "on_demand"):
        for name, b in before["context"][group].items():
            a = after["context"][group].get(name)
            if a:
                rows.append(f"{name:28} {b['tokens']:8} {a['tokens']:8} {a['tokens'] - b['tokens']:+8}")
    return "\n".join(rows)


# -- main ---------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--runs", type=int, default=20, help="measured runs per case (default 20)")
    ap.add_argument("--warmup", type=int, default=3, help="discarded runs per case (default 3)")
    ap.add_argument("--json", action="store_true", help="print the report as JSON")
    ap.add_argument("--capture", type=Path, help="directory where stdout, stderr and exit code of each case are saved")
    ap.add_argument("--cases", help="comma-separated case names (default: all)")
    ap.add_argument("--compare", nargs=2, metavar=("BEFORE", "AFTER"), type=Path, help="compare two JSON reports")
    args = ap.parse_args(argv)
    if args.compare:
        print(compare(*(json.loads(p.read_text(encoding="utf-8")) for p in args.compare)))
        return 0
    if args.runs < 5:
        ap.error("--runs must be at least 5 to get a dispersion")

    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_ENV_FILE"}
    with tempfile.TemporaryDirectory(prefix="mth-bench-") as tmp:
        bare = Path(tmp) / "unadopted"
        bare.mkdir()
        subprocess.run(["git", "init", "-q", str(bare)], check=True)
        scratch = Path(tmp) / "run"
        scratch.mkdir()
        message = Path(tmp) / "COMMIT_EDITMSG"
        message.write_text(COMMIT_MESSAGE, encoding="utf-8")
        selected = [c for c in cases(ROOT, bare, message) if not args.cases or c.name in args.cases.split(",")]
        if args.capture:
            args.capture.mkdir(parents=True, exist_ok=True)
        report: dict = {"commit": subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True,
                                                 text=True).stdout.strip(),
                        "runs": args.runs, "warmup": args.warmup,
                        "rss_method": "gnu-time" if HAVE_TIME else "wait4 (inflated by the benchmark RSS)", "python": python311(), "latency": {}}
        outputs: dict[str, str] = {}
        for case in selected:
            res = measure(case, args.runs, args.warmup, env, scratch, args.capture)
            report["latency"][case.name] = {"seconds": summary(res.seconds),
                                            "rss_kb": summary([float(x) for x in res.rss_kb]),
                                            "returncode": res.returncode, "stable": len(res.outputs) == 1,
                                            "control": case.control}
            outputs[case.name] = res.last_stdout
        report["context"] = context_report(outputs)
    print(json.dumps(report, indent=2, ensure_ascii=False) if args.json else table(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
