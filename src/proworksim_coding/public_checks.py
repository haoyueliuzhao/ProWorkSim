"""Runs inside a networkless actor. Discover from the current public checkout only."""

import os
from pathlib import Path
import re
import shlex
import signal
import subprocess
import tempfile


def words(text):
    parts = re.sub("([a-z])([A-Z])", r"\1 \2", text).lower()
    return set(re.findall("[a-z0-9]{3,}", parts)) - {
        "tests",
        "test",
        "models",
        "django",
        "model",
        "the",
        "and",
        "for",
        "with",
        "from",
    }


def targets(files, runner):
    result = set()
    for path in files:
        if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_./-]*\.py", path) or ".." in path:
            continue
        file = Path(path)
        if runner == "django":
            if len(file.parts) >= 3 and file.parts[0] == "tests" and file.name.startswith("test"):
                result.add(file.parts[1])
        elif file.name.startswith("test_") or file.name.endswith("_test.py"):
            result.add(path)
    return sorted(result)


def ranked(names, query):
    keys = words(query)

    def rank(name):
        hits = words(name) & keys
        return (-len(hits), -sum(len(w) for w in hits), len(name), name)

    return [dict(target=x, matched=sorted(words(x) & keys)) for x in sorted(names, key=rank)[:6]]


def test_index(base, tree, entry, issue):
    def git_text(*args):
        return subprocess.check_output(["git", *args], cwd="/testbed").decode(errors="replace")

    files = git_text("ls-tree", "-r", "--name-only", tree).splitlines()
    names = targets(files, entry["runner"])
    diff = git_text("diff", "--name-only", base, tree)
    return names, ranked(names, diff or issue)


def materialize(root, tree):
    # A temporary Git index preserves the worker's actual files and staging area.
    env = dict(os.environ, GIT_INDEX_FILE=str(root.parent / "idx"))
    root.mkdir()
    for args in (["read-tree", tree], ["checkout-index", "--all", "--prefix=" + str(root) + "/"]):
        subprocess.run(
            ["git", *args],
            cwd="/testbed",
            env=env,
            check=True,
            stdout=subprocess.DEVNULL,
            timeout=25,
        )


def execute_public(entry, target, tree, *, seconds=90):
    with tempfile.TemporaryDirectory(prefix="public-check-") as work:
        root = Path(work) / "repo"
        materialize(root, tree)
        args = shlex.split(entry["command"].removeprefix("cd /testbed && ")) + [target]
        env = dict(
            os.environ, PYTHONPATH=str(root), PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1"
        )
        with tempfile.TemporaryFile() as log:
            proc = subprocess.Popen(
                args,
                cwd=root,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            try:
                code = proc.wait(timeout=seconds)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.wait()
                code = -1
            log.seek(max(0, log.tell() - 16000))
            raw = log.read().decode(errors="replace").replace(str(root), "<snapshot>")
        return dict(tree=tree, exit_code=code, output=raw)


def check_public(entry, base, tree, mode, target, names, *, seconds=90):
    if mode == "find":
        return None, dict(
            available=ranked(names, target),
            note="Select one exact target. Discovery is not execution.",
        )
    if mode not in ("run", "compare") or target not in names:
        return dict(invalid=True, target=target, mode=mode), dict(
            status="invalid_target",
            available=ranked(names, target),
            note="No run. Select one exact listed target.",
        )
    rows = []
    for version in dict.fromkeys([base, tree] if mode == "compare" else [tree]):
        try:
            result = execute_public(entry, target, version, seconds=seconds)
        except (OSError, subprocess.SubprocessError) as exc:
            result = dict(
                tree=version,
                exit_code=None,
                output="Checkout or runner unavailable: " + type(exc).__name__,
            )
        rows.append(result)
    receipt = dict(target=target, mode=mode, runs=rows)
    display = [
        dict(tree=r["tree"], exit_code=r["exit_code"], tail=r["output"][-2400:]) for r in rows
    ]
    return receipt, dict(
        target=target,
        base=base,
        checkout=tree,
        runs=display,
        note="Compare observed behavior. Exit -1 means timeout. A setup error or zero cases cannot establish correctness.",
    )


PUBLIC_MAX_SECONDS = 90


def public_schema(function):
    """Exact on-wire public_test contract shared by the owner and investigator."""
    params = function["parameters"]
    props = params["properties"]
    props.pop("rejection", None)
    props["timeout"] = dict(
        anyOf=[
            dict(type="integer", minimum=1, maximum=PUBLIC_MAX_SECONDS),
            dict(type="string", pattern=r"^(?:[1-9]|[1-8][0-9]|90)$"),
        ],
        description="Optional seconds per checkout (1 to 90, default 90).",
    )
    props["target"].update(minLength=1, pattern=r"\S")
    params.update(required=["mode", "target"], additionalProperties=False)
    if "finding" in props:
        params["dependencies"] = {"finding": {"properties": {"mode": {"enum": ["compare"]}}}}
    function["description"] += (
        " Use mode and target, never command or flags. Example: public_test(mode='compare', target='<one listed target>')."
    )


def public_arguments(params, raw):
    """Never execute a model command through the constrained public launcher."""

    def error(field, expected):
        return {
            "field": field,
            "expected": expected,
            "status": "rejected",
            "executed": False,
            "hint": "Use mode and target only, e.g. mode=find with target set to a keyword. Use terminal for shell commands.",
        }

    props = params["properties"]
    if not isinstance(raw, dict):
        return error("arguments", "JSON object")
    for k in raw:
        if k not in props:
            return error(k, list(props))
    for k, p in props.items():
        if k not in raw and k not in params["required"]:
            continue
        v = raw.get(k)
        if k == "timeout":
            if isinstance(v, str) and re.fullmatch(p["anyOf"][1]["pattern"], v):
                continue
            bounds = p["anyOf"][0]
            if type(v) is not int or not bounds["minimum"] <= v <= bounds["maximum"]:
                return error(k, "1 to 90 seconds")
        elif (
            not isinstance(v, str)
            or ("enum" in p and v not in p["enum"])
            or (k == "target" and not v.strip())
        ):
            return error(k, p.get("enum", "nonempty text"))
    if "finding" in raw and raw["mode"] != "compare":
        return error("mode", "compare with finding")
    return None
