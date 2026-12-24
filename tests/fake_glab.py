"""Minimal fake of the `glab` CLI for end-to-end tests (no network): only `glab api` and `glab auth status`.

State lives in $FAKE_GLAB_STATE; merges are performed against the bare repo in $FAKE_GLAB_REMOTE with real
merge commits. Behaviour knobs: $FAKE_GLAB_PIPELINE = success | failed | none | running (merge requests),
$FAKE_GLAB_BRANCH_CI = the same for the pipeline of a commit,
$FAKE_GLAB_AUTH = yes | no, $FAKE_GLAB_VERSION (default 1.50.0), $FAKE_GLAB_MERGE_METHOD (default merge), $FAKE_GLAB_REQUIRE_PIPELINE (default yes),
$FAKE_GLAB_FAIL = a path fragment whose request fails with a token in its error text.
Anything the spec does not use is rejected.
"""
import json
import os
import subprocess
import sys
import tempfile
from urllib.parse import parse_qs, unquote, urlsplit

STATE = os.environ["FAKE_GLAB_STATE"]
REMOTE = os.environ["FAKE_GLAB_REMOTE"]


def load():
    if os.path.exists(STATE):
        with open(STATE) as fh:
            return json.load(fh)
    return {"mrs": [], "releases": [], "calls": []}


def save(state):
    with open(STATE, "w") as fh:
        json.dump(state, fh)


def git(*args, cwd=None):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)


def fields(argv):
    out, i = {}, 0
    while i < len(argv):
        if argv[i] == "-f":
            key, _, value = argv[i + 1].partition("=")
            out[key] = value
            i += 2
        else:
            i += 1
    return out


def head_of(branch):
    """The commit a merge request would merge: the tip of its source branch in the bare repo."""
    return subprocess.run(["git", "--git-dir", REMOTE, "rev-parse", f"refs/heads/{branch}"], capture_output=True, text=True).stdout.strip()


def reply(payload):
    print(json.dumps(payload))
    return 0


def fail(message, code=1):
    print(message, file=sys.stderr)
    return code


def api(argv, state):
    if argv[:1] != ["--hostname"] or argv[2] != "-X":
        return fail(f"fake glab: unsupported api call {argv}", 2)
    method, target = argv[3], argv[4]
    body = fields(argv[5:])
    url = urlsplit(target)
    parts = url.path.split("/", 2)  # projects, <group%2Fproject>, rest
    rest = unquote(parts[2]) if len(parts) > 2 else ""
    query = {k: v[0] for k, v in parse_qs(url.query).items()}
    state["calls"].append(f"{method} {rest}")
    leak = os.environ.get("FAKE_GLAB_FAIL")
    if leak and leak in rest:
        return fail("401 Unauthorized: PRIVATE-TOKEN: " + "glpat-" + "SECRET" + "1" * 12 + " rejected")  # built, never a literal
    if method == "GET" and rest == "":
        return reply({"merge_method": os.environ.get("FAKE_GLAB_MERGE_METHOD", "merge"),
                      "only_allow_merge_if_pipeline_succeeds": os.environ.get("FAKE_GLAB_REQUIRE_PIPELINE", "yes") == "yes"})
    if method == "GET" and rest == "pipelines":  # the CI of a commit of the integration branch
        mode = os.environ.get("FAKE_GLAB_BRANCH_CI", "success")
        return reply([] if mode == "none" else [{"status": mode, "sha": query["sha"]}])
    if method == "GET" and rest == "merge_requests":
        found = [{"iid": m["iid"]} for m in state["mrs"] if m["source"] == query["source_branch"]
                 and m["target"] == query["target_branch"] and m["state"] == "opened"]
        return reply(found[:1])
    if method == "POST" and rest == "merge_requests":
        iid = len(state["mrs"]) + 1
        state["mrs"].append({"iid": iid, "source": body["source_branch"], "target": body["target_branch"],
                             "title": body["title"], "description": body["description"], "state": "opened"})
        return reply({"iid": iid})
    if method == "GET" and rest.startswith("merge_requests/"):
        mode = os.environ.get("FAKE_GLAB_PIPELINE", "success")
        mr = next(m for m in state["mrs"] if m["iid"] == int(rest.split("/")[1]))
        pipeline = None if mode == "none" else {"status": mode, "sha": head_of(mr["source"]),
                                                "web_url": "https://gitlab.com/o/r/-/pipelines/1"}
        return reply({"iid": mr["iid"], "head_pipeline": pipeline})
    if method == "PUT" and rest.endswith("/merge"):
        mr = next(m for m in state["mrs"] if m["iid"] == int(rest.split("/")[1]))
        if body.get("squash") != "false" or body.get("should_remove_source_branch") != "false":
            return fail("fake glab: merge must keep the branch and not squash", 2)
        if "sha" in body and body["sha"] != head_of(mr["source"]):
            return fail("409 Branch has been updated since the pipeline ran (sha does not match)")
        subject, _, message = body["merge_commit_message"].partition("\n\n")
        with tempfile.TemporaryDirectory() as tmp:
            git("clone", "-q", REMOTE, tmp)
            git("checkout", "-q", mr["target"], cwd=tmp)
            git("-c", "core.hooksPath=/dev/null", "merge", "--no-ff", f"origin/{mr['source']}", "-m", subject, "-m", message, cwd=tmp)
            git("push", "-q", "origin", mr["target"], cwd=tmp)
        mr["state"] = "merged"
        return reply({"iid": mr["iid"], "state": "merged"})
    if method == "GET" and rest.startswith("releases/"):
        return reply({"tag_name": rest.split("/", 1)[1]}) if rest.split("/", 1)[1] in state["releases"] else fail("404 Not Found")
    if method == "POST" and rest == "releases":
        state["releases"].append(body["tag_name"])
        return reply({"tag_name": body["tag_name"]})
    return fail(f"fake glab: unsupported {method} {rest}", 2)


def main(argv):
    if argv[:1] == ["--version"]:
        print(f"glab {os.environ.get('FAKE_GLAB_VERSION', '1.50.0')} (2025-01-01)")
        return 0
    if argv[:2] == ["auth", "status"]:
        return 0 if os.environ.get("FAKE_GLAB_AUTH", "yes") == "yes" else fail("not logged in")
    if argv[:1] == ["api"]:
        state = load()
        code = api(argv[1:], state)
        save(state)
        return code
    return fail(f"fake glab: unsupported {argv}", 2)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
