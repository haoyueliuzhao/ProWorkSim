"""Pro v2 intake. Calibration is outside the five-stage panel."""

import os, sys, json, hashlib, collections, subprocess, re
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
import pro_v374 as pro
from pro_v374 import read, TASKS, DATA, stamped

ART = pro.ART.parent / "local-v376"
TABLE = DATA / "public/SWE-bench_Pro/test.jsonl"
RAW = list(map(json.loads, TABLE.read_text().splitlines()))
CAL = [76, 442, 231, 504, 4, 122]


def sha(x):
    return hashlib.sha256(x).hexdigest()


def fixed(path, data):
    if path.exists():
        assert read(path) == data, path
    else:
        stamped(path, data)


def inventory():
    v = TASKS.parent
    assert len(RAW) == len({x["instance_id"] for x in RAW}) == 642
    hard = set((v / "hard51_ids.txt").read_text().splitlines())
    assert len(hard) == 51 and hard <= {x["instance_id"] for x in RAW}
    paths = [
        ART.parent / "osa-conditional-organization-v280/v283/protocol.json",
        ART.parent / "osa-conditional-organization-v280/v283/preflight-protocol.json",
        ART.parent / "local-v374/protocol.json",
        ART.parent / "local-v375/transfer/targets.json",
        ART.parent / "local-v375/transfer/pilot.json",
    ]
    used = [p.read_text() for p in paths]
    hashes = {s[66:]: s[:64] for s in (v / "SHA256SUMS").read_text().splitlines() if len(s) > 66}
    rows = []
    for i, x in enumerate(RAW):
        iid = x["instance_id"]
        prior = [str(p.relative_to(ART.parent)) for p, t in zip(paths, used) if iid in t]
        if i in CAL:
            prior += ["v376-calibration"]
        d = TASKS / iid
        for filename in [
            "instruction.md",
            "tests/config.json",
            "tests/test.sh",
            "tests/test_patch.patch",
            "solution/gold_patch.diff",
            "environment/Dockerfile",
        ]:
            assert hashes["tasks/" + iid + "/" + filename] == sha((d / filename).read_bytes()), (
                i,
                filename,
            )
        statement = " ".join(x["problem_statement"].split())
        rows.append(
            dict(
                row=i,
                iid=iid,
                repo=x["repo"],
                lang=x["repo_language"],
                hard=iid in hard,
                previous=prior,
                base=x["base_commit"],
                issue=sha(statement.lower().encode()),
                public_size=len((d / "instruction.md").read_bytes()),
                title=statement[:168],
            )
        )
    groups = collections.Counter(x["lang"] for x in rows)
    assert groups == dict(go=256, python=237, js=145, ts=4)
    fixed(
        ART / "catalog.json",
        dict(
            source=read(DATA / "meta/SWE-bench_Pro.hf.json")["sha"],
            upstream=subprocess.check_output(
                ["git", "-C", str(v), "rev-parse", "HEAD"], text=True
            ).strip(),
            config="default",
            public_sha=sha(TABLE.read_bytes()),
            release_sha=sha((v / "SHA256SUMS").read_bytes()),
            language=groups,
            rows=rows,
        ),
    )
    fixed(
        ART / "calibration.json",
        dict(
            tasks=CAL,
            cap=1000000,
            seed=37600,
            arm="S",
            model="Qwen/Qwen3.5-9B",
            thinking=True,
            purpose="independent short calibration of checkout, native tools, edits, tested candidate and delivery; no extrapolation of language pass rates",
            compare="Two per language. Use only languages with a scored trajectory and a real edit. Prefer matched Python/Go clusters. JS at most six clusters.",
        ),
    )
    print(groups, collections.Counter(x["lang"] for x in rows if not x["previous"]))


def controls():
    out = ART / "controls"
    out.mkdir(exist_ok=True)
    prepared = ART.parent / "local-v375/transfer/additional"
    for p in prepared.glob("pro-*.json"):
        for iid, row in read(p).items():
            if iid in [RAW[n]["instance_id"] for n in CAL] and row["ok"]:
                assert all(
                    sha((TASKS / iid / k).read_bytes()) == h for k, h in row["hashes"].items()
                )
                fixed(out / (iid + ".json"), row)
    with ThreadPoolExecutor(3) as pool:
        jobs = [
            pool.submit(gate, i, "calibration")
            for i in CAL
            if not (out / (RAW[i]["instance_id"] + ".json")).exists()
        ]
        for job in jobs:
            job.result()


def gate(i, stage):
    iid = RAW[i]["instance_id"]
    dest = ART / "controls" / (iid + ".json")
    if dest.exists():
        return read(dest)
    d = pro.LOGS / "v376" / stage / iid
    row = dict(instance_id=iid, repo=RAW[i]["repo"], ok=False)
    try:
        row.update(pro.image(iid))
        directory = TASKS / iid
        assert (
            directory / "environment/Dockerfile"
        ).read_text().strip() == "FROM ghcr.io/scaleapi/swe-bench_pro-v2:" + iid
        row["hashes"] = {
            str(p.relative_to(directory)): sha(p.read_bytes())
            for p in sorted(directory.rglob("*"))
            if p.is_file()
        }

        def run(name, patch):
            path = d / name
            if (path / "result.json").exists():
                return read(path / "result.json")
            return pro.grade(iid, row, patch, path)

        g = run("gold", (directory / "solution/gold_patch.diff").read_bytes())
        row.update(actor_head=g["actor_head"], base_tree=g["base_tree"], gold=g["resolved"])
        if g["resolved"]:
            empty = run("empty", b"")
            row.update(
                empty=empty["resolved"],
                target=g["fail_to_pass"]["total"],
                regression=g["pass_to_pass"]["total"],
                ok=not empty["resolved"]
                and not empty["pass_to_pass"]["missing"]
                and bool(empty["fail_to_pass"]["missing"]),
            )
    except Exception as exc:
        row.update(error=type(exc).__name__, diagnostic=str(getattr(exc, "stderr", b""))[-240:])
        print(i, str(exc)[:250], row["diagnostic"], flush=True)
    fixed(dest, row)
    print(i, row.get("gold"), row.get("empty"), row["ok"], flush=True)
    return row


if __name__ == "__main__":
    os.umask(0o077)
    {"inventory": inventory, "controls": controls}[sys.argv[1]]()
