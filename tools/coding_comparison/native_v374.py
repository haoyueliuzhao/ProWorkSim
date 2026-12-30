"""Frozen no-experience panel. Never continue a generation with a partial identity."""

import os, sys, random, time, subprocess
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from native_v370 import P, r
from pro_v374 import ART, grade, TASKS
from pro_v374 import public
from native_v347 import devices

PLAN = ART / "protocol.json"
IPC = r.DATA / "runs/q74m"
LIFE = 72 * 3600


def freeze():
    assert not PLAN.exists()
    panel = r.read(ART / "panel.json")
    names = panel["groups"]["verified"]
    assert len(names) == 9 and all(x["ok"] for x in r.read(ART / "controls.json").values())
    assert r.read(ART.parent / "local-v373/recovery.json")["passed"]
    assert [x["finished"] for x in r.read(ART.parent / "local-v373/delivery.json")] == [False, True]
    assert all(
        r.read(ART / ("smoke-" + k + ".json"))["finished"]
        for k in ("verified", "openlibrary", "qutebrowser", "ansible")
    )
    pro = {}
    for repo, order in r.read(ART / "pro.json")["order"].items():
        ready = r.read(ART / ("pro-" + repo.split("/")[1] + ".json"))
        group = [i for i in order if i in ready and ready[i]["ok"]]
        assert len(group) == 5
        for iid in group:
            row = ready[iid]
            assert row["repo"] == repo and row["gold"] and not row["empty"] and row["target"] > 0
            assert public(iid, row)["requirements"]
            pro[iid] = row
    assert len(set(names + list(pro))) == 24
    p = r.read(ART.parent / "local-v372/g3.json")
    files = [
        *sorted((r.CODE / "src/proworksim_coding").glob("*.py")),
        *(r.CODE / k for k in p["files"] if k.startswith("tools/") and k.endswith(".py")),
        HERE,
        *(HERE.with_name(k + "_v374.py") for k in ["pro", "smoke", "prepare"]),
        *ART.glob("*.json"),
        HERE.with_name("trace_v373.py"),
    ]
    jobs = []
    for seed in (37401, 37402):
        rng = random.Random(seed)
        tasks = names + list(pro)
        rng.shuffle(tasks)
        for iid in tasks:
            jobs.extend([[iid, f"{a}-{seed}"] for a in rng.sample(["S", "F", "D"], 3)])
    r.write(
        PLAN,
        dict(
            profile="v374",
            jobs=jobs,
            verified=names,
            pro=pro,
            seeds=[37401, 37402],
            arms=["S", "F", "D"],
            model=p["model"],
            thinking=True,
            team_tokens=5000000,
            context=131072,
            api=False,
            experience=False,
            cn=False,
            benchmark_reporting="separate; complete triplets by seed; show coverage, target and regression failures separately",
            primary="correct nonempty explicit finish; average seeds within issue",
            cost="sum all attempted tokens including failures / correct deliveries",
            information="blind review of evidence, owner prior inputs, applicability and actual use. Unknown is not negative.",
            files={str(x.relative_to(r.CODE)): r.digest(x) for x in files},
            sdk_files=p["sdk_files"],
            max_cards=5,
        ),
    )
    print("sealed", len(jobs), r.digest(PLAN), jobs[:3])


def slots(units):
    offline = not (r.DATA / "runs/local-v375e/released").exists()
    left = (3 if offline else 5) - len(units)
    if left <= 0:
        return []
    try:
        v = devices(timeout=45)
    except (OSError, subprocess.SubprocessError):
        return []
    free = set(v) - {u["card"] for u in units.values()} - ({6, 7} if offline else set())
    return sorted(free, key=lambda i: -v[i][0])[: min(2, left)]


def main(op, *args):
    assert os.getuid() and (r.DATA / "runs/benchmark-intake-20261130").is_dir()
    os.umask(0o077)
    if op == "freeze":
        return freeze()
    p = r.read(PLAN)
    r.configure("v374", HERE)
    P.ROOT = P.host.ROOT = r.DATA
    P.RUN = r.base.RUN
    if op not in ("serve", "queue"):
        for root, files in [(r.CODE, p["files"]), (r.CACHE / "src/asyncode-sdk", p["sdk_files"])]:
            for k, h in files.items():
                if r.digest(root / k) != h:
                    raise ValueError(k)
    if op == "launch":
        assert not P.WORK.exists() and len(p["jobs"]) == 144
        IPC.mkdir()
        (IPC / "local-v353").symlink_to(P.WORK, target_is_directory=True)
        return P.launch(lifetime=LIFE)
    if op == "serve":
        P.resources.WORK = IPC / "local-v326r1"
        return r.serve("v353", *args, probe_timeout=60)
    if op in ("queue", "generate") and Path(sys.executable) != r.PY:
        os.execv(str(r.PY), [str(r.PY), str(HERE), op, *args])
    if op == "queue":
        (P.WORK / "started").touch(exist_ok=False)
        return P.queue(
            p, admission=slots, capacity_check=r.capacity, lifetime=LIFE - 300, max_cards=5
        )
    iid, arm, slot = args
    assert [iid, arm] in p["jobs"]
    row = p["pro"].get(iid)
    folder = P.WORK / "generation" / arm / iid
    if row:
        for k, h in row["hashes"].items():
            if r.digest(TASKS / iid / k) != h:
                raise ValueError(k)
    if op == "score":
        if not row:
            return r.scorer().score(iid, arm, P.LABEL, P.LABEL, frozen_panel=ART / "panel.json")
        out = P.WORK / "scores" / arm / iid
        raw = r.read(folder / "prediction.json")["model_patch"].encode()
        result = grade(iid, row, raw, out)
        r.write(out / "score.json", result)
        return
    assert op == "generate" and not folder.exists()
    from proworksim_coding.pool import run

    group, seed = arm.split("-")
    model = r.Local(
        P.WORK / f"runtime-Q-{slot}/inference.sock", folder, p["team_tokens"], p["model"], int(seed)
    )
    model.delivery_guard = True
    task = (
        public(iid, row)
        if row
        else dict(r.base.public_task(ART / "panel.json", iid), gap_assignment=True)
    )
    start = time.monotonic()
    term = run(task, dict(S="S", F="F3", D="D0")[group], model, folder)
    assert term["tokens"] == model.used <= p["team_tokens"]
    r.write(
        folder / "arm.json",
        dict(group=group, seed=int(seed), seconds=time.monotonic() - start, logical=model.used),
    )


if __name__ == "__main__":
    main(*sys.argv[1:])
