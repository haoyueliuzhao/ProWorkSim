"""Same V2 grader and assertions. Bound Go to the two allocated CPUs, retain empty-parser diagnostics."""

import ast, hashlib, json, subprocess as sp, uuid
from intake_v376 import sha, TASKS, read, stamped, pro, RAW, ART, fixed
from pro_v374 import docker


def grade(iid, row, patch, folder):
    # Gold, empty and agent diffs are applied to separate, fresh containers.
    name = "pws-v376-" + uuid.uuid4().hex
    tests = TASKS / iid / "tests"
    folder.mkdir(parents=True, exist_ok=False)
    docker(
        "create",
        *(["-e", "GOMAXPROCS=2"] if row.get("bounded_go") else []),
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
        if not json.loads(output).get("tests"):
            for channel in ("stdout", "stderr"):
                try:
                    err = call(
                        "tail", "-c", "4096", "/logs/verifier/run-script-" + channel + ".txt"
                    )
                except sp.CalledProcessError:
                    continue
                (folder / (channel + ".tail")).write_bytes(err)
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
            parsed=len(json.loads(output)["tests"]),
            base_tree=tree,
            actor_head=head,
            patch_sha256=hashlib.sha256(patch).hexdigest(),
            **groups,
        )
        stamped(folder / "result.json", result)
        return result
    finally:
        docker("rm", "-f", name)


def bounded(i):
    iid = RAW[i]["instance_id"]
    src = ART / "controls" / (iid + ".json")
    import shutil

    if not src.exists() or "error" in read(src):
        assert shutil.disk_usage(pro.base.DATA).free > 150 * 1024**3
        assert not read(ART / "catalog.json")["rows"][i]["previous"]
        root = TASKS / iid
        assert (
            root / "environment/Dockerfile"
        ).read_text().strip() == "FROM ghcr.io/scaleapi/swe-bench_pro-v2:" + iid
        row = dict(
            instance_id=iid,
            repo=RAW[i]["repo"],
            **pro.image(iid),
            hashes={
                str(p.relative_to(root)): sha(p.read_bytes())
                for p in sorted(root.rglob("*"))
                if p.is_file()
            },
        )
    else:
        row = read(src)
    assert RAW[i]["repo_language"] == "go"
    row.update(bounded_go=True, ok=False)
    dest = ART / "go" / (iid + ".json")
    dest.parent.mkdir(exist_ok=True)
    d = pro.LOGS / "v376" / "go" / iid

    def test(role, patch):
        folder = d / role
        if (folder / "result.json").exists():
            return read(folder / "result.json")
        return grade(iid, row, patch, folder)

    g = test("gold", (TASKS / iid / "solution/gold_patch.diff").read_bytes())
    row.update(
        gold=g["resolved"],
        gold_cases=g["parsed"],
        actor_head=g["actor_head"],
        base_tree=g["base_tree"],
    )
    if g["resolved"]:
        b = test("empty", b"")
        row.update(
            empty=b["resolved"],
            empty_cases=b["parsed"],
            target=g["fail_to_pass"]["total"],
            regression=g["pass_to_pass"]["total"],
            ok=not b["resolved"]
            and b["parsed"] > 0
            and bool(b["fail_to_pass"]["missing"])
            and not b["pass_to_pass"]["missing"],
        )
    fixed(dest, row)
    print(i, row["ok"], g["parsed"], flush=True)


if __name__ == "__main__":
    import sys, os
    from concurrent.futures import ThreadPoolExecutor

    os.umask(0o077)
    with ThreadPoolExecutor(3) as workers:
        list(workers.map(bounded, map(int, sys.argv[1:])))
