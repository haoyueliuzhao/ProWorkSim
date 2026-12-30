"""SWE-bench Pro V2 offline verifier adapter. Actor input never references verifier files."""

import ast
import concurrent.futures as cf
import hashlib
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import uuid
import shutil
import tempfile

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from prepare_v374 import ART, DATA, read, base

TASKS = DATA / "src/pro-v2/v2/tasks"
LOGS = base.DATA / "runs/v374-pro"
DOCKER = [
    "docker",
    "-H",
    "unix://" + str(base.DATA / "runs/software-panel-v053/docker/docker.sock"),
]
MIRROR = "ghcr.nju.edu.cn/scaleapi/swe-bench_pro-v2:"


def docker(*args, timeout=90, **kw):
    return sp.run(
        [*DOCKER, *args], timeout=timeout, check=True, stdout=sp.PIPE, stderr=sp.PIPE, **kw
    ).stdout


def stamped(path, data):
    tmp = path.with_suffix(".partial")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    tmp.replace(path)


def image(iid):
    tag = MIRROR + iid
    try:
        docker("image", "inspect", tag)
    except sp.CalledProcessError:
        if shutil.disk_usage(base.DATA).free < 120 * 1024**3:
            raise ValueError("disk reserve")
        docker("pull", "--platform", "linux/amd64", tag, timeout=900)
    info = json.loads(docker("image", "inspect", tag))[0]
    assert not info["Config"].get("Volumes")
    assert info["Config"]["WorkingDir"] in ["/testbed", "/app"]
    return dict(
        actor_image=info["Id"],
        directory=info["Config"]["WorkingDir"],
        bytes=info["Size"],
        manifest=info["RepoDigests"][0].split("@")[-1],
    )


def public(iid, row):
    issue = (TASKS / iid / "instruction.md").read_text()
    refs = [
        line.strip()
        for line in issue.splitlines()
        if line.strip().startswith(("- ", "* ")) and len(line) < 320
    ][:4]
    if not refs:
        refs = [s for s in issue.splitlines()[2:] if 12 < len(s) < 320][:2]
    return dict(
        instance_id=iid,
        public_tests=None,
        actor_image=row["actor_image"],
        base_tree=row["base_tree"],
        actor_head=row["actor_head"],
        checkout_dir=row["directory"],
        issue=issue,
        requirements={f"R{i + 1}": q for i, q in enumerate(refs)},
        gap_assignment=True,
    )


def grade(iid, row, patch, folder):
    # Gold, empty and agent diffs are applied to separate, fresh containers.
    name = "pws-v374-" + uuid.uuid4().hex
    tests = TASKS / iid / "tests"
    folder.mkdir(parents=True, exist_ok=False)
    docker(
        "create",
        "--name",
        name,
        "--init",
        "--network=none",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--memory=6g",
        "--memory-swap=6g",
        "--cpus=2",
        "--pids-limit=512",
        "--entrypoint",
        "/bin/bash",
        row["actor_image"],
        "-c",
        "sleep 3300",
    )
    try:
        docker("start", name)

        def call(*a, **kw):
            return docker("exec", "-i", name, *a, **kw)

        head, tree = (
            call("bash", "-ec", "git rev-parse HEAD; git add -A -- .; git write-tree")
            .decode()
            .splitlines()
        )
        if row.get("actor_head"):
            assert head == row["actor_head"] and tree == row["base_tree"]
        if patch:
            call("git", "apply", "--binary", "-", input=patch)
        docker("cp", str(tests), name + ":/tests")
        call("mkdir", "-p", "/logs/verifier")
        try:
            log = call("bash", "/tests/test.sh", timeout=3010)
        except sp.CalledProcessError as ex:
            log = ex.stdout + ex.stderr
        (folder / "verifier.log").write_bytes(log)
        reward = call("cat", "/logs/verifier/reward.txt").strip()
        output = call("cat", "/tmp/output.json")
        (folder / "tests.json").write_bytes(output)
        cfg = read(tests / "config.json")
        passed = {x["name"] for x in json.loads(output)["tests"] if x["status"] == "PASSED"}
        groups = {}
        for k in ["fail_to_pass", "pass_to_pass"]:
            expected = set(ast.literal_eval(cfg[k]) if isinstance(cfg[k], str) else cfg[k])
            groups[k] = dict(total=len(expected), missing=sorted(expected - passed))
        assert groups["fail_to_pass"]["total"] and reward in [b"1", b"0"]
        assert (reward == b"1") == all(not x["missing"] for x in groups.values())
        result = dict(
            resolved=reward == b"1",
            base_tree=tree,
            actor_head=head,
            patch_sha256=hashlib.sha256(patch).hexdigest(),
            **groups,
        )
        stamped(folder / "result.json", result)
        return result
    finally:
        docker("rm", "-f", name)


def gate(repo, names, limit, tag):
    dest = ART / ("pro-" + repo.split("/")[1] + ".json")
    out = read(dest) if dest.exists() else {}
    for iid in names[:limit]:
        if sum(x.get("ok", False) for x in out.values()) >= 5:
            break
        if iid in out:
            continue
        d = LOGS / tag / iid
        row = dict(instance_id=iid, repo=repo, ok=False)
        try:
            row.update(image(iid))
            directory = TASKS / iid
            assert (
                directory / "environment/Dockerfile"
            ).read_text().strip() == "FROM ghcr.io/scaleapi/swe-bench_pro-v2:" + iid
            row["hashes"] = {
                str(p.relative_to(directory)): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in sorted(directory.rglob("*"))
                if p.is_file()
            }
            g = grade(iid, row, (directory / "solution/gold_patch.diff").read_bytes(), d / "gold")
            row.update(actor_head=g["actor_head"], base_tree=g["base_tree"], gold=g["resolved"])
            if g["resolved"]:
                empty = grade(iid, row, b"", d / "empty")
                row.update(
                    empty=empty["resolved"],
                    target=g["fail_to_pass"]["total"],
                    regression=g["pass_to_pass"]["total"],
                    ok=not empty["resolved"]
                    and not empty["pass_to_pass"]["missing"]
                    and bool(empty["fail_to_pass"]["missing"]),
                )
        except Exception as ex:
            row["error"] = type(ex).__name__
            print(iid, str(ex)[:180], getattr(ex, "stderr", b"")[-250:], flush=True)
        out[iid] = row
        stamped(dest, out)
        print(iid, row["ok"], flush=True)
        if row.get("error"):
            break


if __name__ == "__main__":
    os.umask(0o077)
    with cf.ThreadPoolExecutor(3) as pool:
        jobs = [
            pool.submit(gate, k, seq, int(sys.argv[1]), sys.argv[2])
            for k, seq in read(ART / "pro.json")["order"].items()
        ]
        for j in jobs:
            j.result()
