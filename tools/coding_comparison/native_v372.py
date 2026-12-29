"""G3 only: fixed 30 x 2 x 5 with immutable library and tool contracts."""

import os
import random
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from native_v371 import P, r, evaluate  # noqa: E402
from curate_v372 import ART, OLD, library, fixed  # noqa: E402

SEEDS = (37201, 37202)
ARMS = ("S", "D0", "DP0", "DPA", "DP9")
LIFE = 48 * 3600


def design():
    tasks = r.read(OLD / "G3/admitted.json")["tasks"]
    stages = r.read(OLD / "sequence.json")["groups"]
    control = r.read(OLD / "G3/controls.json")
    assert len(set(tasks)) == len(tasks) == 30 and tasks == stages["G3"]
    assert all(set(tasks).isdisjoint(stages[x]) for x in ["G1", "G2", "G4", "G5"])
    assert all(
        control[i]["ok"] and control[i]["gold"] is True and control[i]["empty"] is False
        for i in tasks
    )
    order = []
    for seed in SEEDS:
        rng = random.Random(seed)
        for iid in tasks:
            arms = list(ARMS)
            rng.shuffle(arms)
            order.extend([[iid, f"{a}-{seed}"] for a in arms])
    return dict(
        tasks=tasks,
        seeds=list(SEEDS),
        jobs=order,
        arms=list(ARMS),
        primary="correct delivery by task, averaged over two seeds",
        contrasts=["DP0-D0", "DPA-DP0", "DP9-DP0", "DPA-DP9", "D0-S", "DP0-S", "DPA-S", "DP9-S"],
        confirmation="none; G4 only after reviewing quality AND measured outcome",
        max_cards=5,
        team_tokens=5000000,
        model="Qwen/Qwen3.5-9B",
        context=131072,
        thinking=True,
        api=False,
        cn=False,
    )


def freeze():
    fixed(ART / "design.json", design())
    parent = r.read(OLD / "g2.json")
    panel = parent["panel"]
    assert r.digest(r.CODE / panel) == parent["files"][panel]
    assert (
        r.read(ART / "sdk.json")["restored"]
        and r.read(ART / "delivery.json")[1]["submitted"] is False
    )
    paths = [
        HERE,
        ART / "design.json",
        ART / "gen.json",
        ART / "quality.json",
        ART / "blind/rubric.md",
        OLD / "G3/controls.json",
        OLD / "G3/admitted.json",
        OLD / "sequence.json",
        r.CODE / panel,
        *sorted((r.CODE / "src/proworksim_coding").glob("*.py")),
        *(r.CODE / k for k in parent["files"] if k.startswith("tools/") and k.endswith(".py")),
    ]
    for name in ["feedback", "curate", "measure"]:
        paths.append(HERE.with_name(name + "_v372.py"))
    for tag in ARMS[2:]:
        paths.extend([ART / (tag[1:] + "-frozen.json"), ART / (tag[1:] + "-revisions.json")])
        assert len(library(tag[1:])) == r.read(ART / "quality.json")[tag[1:]]["active"]
    data = dict(
        **design(),
        profile="v372",
        stage="G3",
        panel=panel,
        sdk_files=parent["sdk_files"],
        files={str(x.relative_to(r.CODE)): r.digest(x) for x in paths},
    )
    fixed(ART / "g3.json", data)
    print("G3", len(data["jobs"]), r.digest(ART / "g3.json"))


def main(op, *args):
    assert os.getuid() and (r.DATA / "runs/benchmark-intake-20261130").is_dir()
    os.umask(0o077)
    if op == "plan":
        return fixed(ART / "design.json", design())
    if op == "freeze":
        return freeze()
    p = r.read(ART / "g3.json")
    r.configure("v372g3", HERE)
    P.ROOT = P.host.ROOT = r.DATA
    P.RUN = r.base.RUN
    P.entry = lambda: [str(HERE)]
    ipc = r.DATA / "runs/g372"
    if op in ("launch", "queue", "generate", "serve", "score"):
        for root, files in ((r.CODE, p["files"]), (r.CACHE / "src/asyncode-sdk", p["sdk_files"])):
            for k, h in files.items():
                if r.digest(root / k) != h:
                    raise ValueError(k)
    if op == "launch":
        assert not P.WORK.exists() and p["jobs"] == design()["jobs"]
        assert len(os.fsencode(ipc / "local-v353/runtime-Q-0" / ("x" * 36))) <= 107
        ipc.mkdir()
        (ipc / "local-v353").symlink_to(P.WORK, target_is_directory=True)
        return P.launch(lifetime=LIFE)
    if op == "serve":
        P.resources.WORK = ipc / "local-v326r1"
        return r.serve("v353", *args, probe_timeout=60)
    if op in ("queue", "generate") and Path(sys.executable) != r.PY:
        os.execv(str(r.PY), [str(r.PY), str(HERE), op, *args])
    if op == "queue":
        (P.WORK / "started").touch(exist_ok=False)
        P.queue(
            p,
            admission=lambda units: r.admit(units)[:2],
            capacity_check=r.capacity,
            lifetime=LIFE - 300,
            max_cards=5,
        )
        evaluate(P.WORK, p)
        from measure_v372 import measure

        measure(P.WORK, p)
        return
    iid, arm, slot = args
    if [iid, arm] not in p["jobs"]:
        raise ValueError("outside panel")
    if op == "score":
        return r.scorer().score(iid, arm, P.LABEL, P.LABEL, frozen_panel=r.CODE / p["panel"])
    assert op == "generate"
    from proworksim_coding.pool import run

    group, seed = arm.split("-")
    folder = P.WORK / "generation" / arm / iid
    if folder.exists():
        raise FileExistsError(folder)
    model = r.Local(
        P.WORK / f"runtime-Q-{slot}/inference.sock", folder, p["team_tokens"], p["model"], int(seed)
    )
    model.delivery_guard = True
    if group in ARMS[2:]:
        model.lessons = library(group[1:])
    start = time.monotonic()
    task = r.base.public_task(r.CODE / p["panel"], iid)
    term = run(task, "S" if group == "S" else "D0", model, folder)
    assert term["tokens"] == model.used <= p["team_tokens"]
    r.write(
        folder / "arm.json",
        dict(group=group, seed=int(seed), seconds=time.monotonic() - start, logical=model.used),
    )


if __name__ == "__main__":
    main(*sys.argv[1:])
