"""Stage-gated G1 and G2; run from the ProWorkSim data checkout."""

import os
from pathlib import Path
import random
import sys
import time

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from native_v370 import P, r  # noqa: E402
from lessons_v371 import ART, compose  # noqa: E402
from proworksim_coding.lesson_store import project  # noqa: E402


def groups():
    p = r.read(ART / "panel.json")
    control = r.read(ART / "controls.json")
    spare = iter(p["spare"])
    out = {}
    for stage in ["G1", "G2"]:
        out[stage] = []
        for iid in p["groups"][stage]:
            while not control[iid]["ok"]:
                iid = next(spare)
            out[stage].append(iid)
    assert len(set(out["G1"] + out["G2"])) == 60
    return out


def verify_scheduler_update(files):
    """Allow only the recorded scheduler delta since the immutable G1 run."""
    amendment = ART / "gpu-admission.json"
    delta = r.read(amendment)
    if r.digest(ART / "g1.json") != delta["parent"]:
        raise ValueError("G1 manifest changed")
    baseline = r.read(ART / "g1.json")["files"]
    allowed = {
        str(HERE.with_name(f"native_v{v}.py").relative_to(r.CODE)) for v in ("347", "3569", "371")
    }
    if set(delta["replacement"]) != allowed or files != baseline | delta["replacement"]:
        raise ValueError("Unregistered change outside the GPU admission update")
    return amendment


def freeze(stage, plan):
    if plan.exists():
        raise FileExistsError(plan)
    sdk = r.read(ART / "sdk.json")
    assert (
        sdk["probe"]["signal"] == "failed_to_passed"
        and sdk["reassigned_received"]
        and sdk["restored"]
    )
    tasks = groups()[stage]
    jobs = []
    rng = random.Random(37101)
    for iid in tasks:
        arms = ["D0"] if stage == "G1" else ["S", "D0", "DA", "D9"]
        rng.shuffle(arms)
        jobs.extend([[iid, a + "-37101"] for a in arms])
    old = r.read(ART.parent / "local-v370/protocol.json")
    paths = [
        HERE,
        HERE.with_name("lessons_v371.py"),
        HERE.with_name("pilot_v371.py"),
        HERE.with_name("native_v370.py"),
        HERE.with_name("prepare_v371.py"),
        ART / "panel.json",
        ART / "controls.json",
        ART / "sdk.json",
        *sorted((r.CODE / "src/proworksim_coding").glob("*.py")),
    ]
    # Freeze executable imports too. Old result artifacts do not control the new panel.
    paths.extend(r.CODE / k for k in old["files"] if k.endswith(".py") and k.startswith("tools/"))
    files = {str(p.relative_to(r.CODE)): r.digest(p) for p in paths}
    if stage == "G2":
        amendment = verify_scheduler_update(files)
        files[str(amendment.relative_to(r.CODE))] = r.digest(amendment)
        assert len(r.read(ART / "G1/index.json")) == 30
        for a, name in [("DA", "astra"), ("D9", "9b")]:
            book = ART / "G1" / (name + "-frozen.json")
            library = r.read(book)
            assert library["author"] == name and project(library, "G1")
            files[str(book.relative_to(r.CODE))] = r.digest(book)
    data = dict(
        profile="v371",
        stage=stage,
        model=old["model"],
        team_tokens=5000000,
        context=131072,
        thinking=True,
        max_cards=5,
        api=False,
        cn=False,
        experience=stage == "G2",
        tasks=tasks,
        panel="artifacts/local-v371/panel.json",
        jobs=jobs,
        sdk_files=old["sdk_files"],
        files=files,
    )
    r.write(plan, data)
    print(stage, len(jobs), r.digest(plan))


def evaluate(root, p):
    from proworksim_coding.progress import dependencies

    rows = []
    for iid, arm in p["jobs"]:
        d = root / "generation" / arm / iid
        end = d / "terminal.json"
        score = root / "scores" / arm / iid / "score.json"
        if not end.exists() or not score.exists():
            rows.append(dict(task=iid, arm=arm, unknown=True))
            continue
        term = r.read(end)
        result = r.read(score)["resolved"]
        ev = r.read(d / "timeline.json")
        usage = sum(r.read(f)["usage"]["total_tokens"] for f in d.glob("calls/*/*/response.json"))
        assert usage == term["tokens"] <= p["team_tokens"]
        base = r.base.public_task(r.CODE / p["panel"], iid)["base_tree"]
        rows.append(
            dict(
                task=iid,
                arm=arm,
                tokens=usage,
                submitted=term["finished"],
                code=result,
                unknown=type(result) is not bool,
                correct=(term["finished"] and result) if type(result) is bool else None,
                dependencies=list(dependencies(ev, base, term["tree"])),
                work_receipts=sum(
                    bool(e.get("handoff"))
                    for e in ev
                    if e["event_type"] in ("work_paused", "assignment_result")
                ),
                presented_lessons=[
                    dict(event=e["event_id"], ids=e["experience_ids"])
                    for e in ev
                    if e.get("experience_ids")
                ],
            )
        )
    r.write(root / "results.json", rows)
    return rows


def main(stage, op, *args):
    assert (
        os.getuid()
        and stage in ("G1", "G2")
        and (r.DATA / "runs/benchmark-intake-20261130").is_dir()
    )
    os.umask(0o077)
    plan = ART / (stage.lower() + ".json")
    if op == "freeze":
        return freeze(stage, plan)
    p = r.read(plan)
    assert (
        stage == p["stage"]
        and p["tasks"] == groups()[stage]
        and len(p["jobs"]) == (30 if stage == "G1" else 120)
    )
    r.configure("v371" + stage.lower(), HERE)
    P.ROOT = P.host.ROOT = r.DATA
    P.RUN = r.base.RUN
    P.entry = lambda: [str(HERE), stage]
    ipc = r.DATA / ("runs/v71" + stage)
    for root, files in ((r.CODE, p["files"]), (r.CACHE / "src/asyncode-sdk", p["sdk_files"])):
        for name, h in files.items():
            if r.digest(root / name) != h:
                raise ValueError(name)
    if op == "launch":
        assert not P.WORK.exists()
        ipc.mkdir()
        (ipc / "local-v353").symlink_to(P.WORK, target_is_directory=True)
        return P.launch(lifetime=r.LIFE)
    if op == "serve":
        P.resources.WORK = ipc / "local-v326r1"
        return r.serve("v353", *args, probe_timeout=60)
    if op in ("queue", "generate") and Path(sys.executable) != r.PY:
        os.execv(str(r.PY), [str(r.PY), str(HERE), stage, op, *args])
    if op == "queue":
        (P.WORK / "started").touch(exist_ok=False)
        P.queue(
            p,
            admission=r.admit,
            capacity_check=r.capacity,
            lifetime=r.LIFE - 300,
            max_cards=p["max_cards"],
        )
        rows = evaluate(P.WORK, p)
        if stage == "G1" and not any(x["unknown"] for x in rows):
            compose([P.WORK / "generation" / a / i for i, a in p["jobs"]], ART / "G1")
            import subprocess

            subprocess.run(
                ["/usr/bin/python3", str(HERE.with_name("pilot_v371.py")), "launch", "G1"],
                check=True,
            )
        return
    iid, arm, slot = args
    if [iid, arm] not in p["jobs"]:
        raise ValueError("outside panel")
    if op == "score":
        return r.scorer().score(iid, arm, P.LABEL, P.LABEL, frozen_panel=r.CODE / p["panel"])
    assert op == "generate"
    from proworksim_coding.pool import run

    folder = P.WORK / "generation" / arm / iid
    group, seed = arm.split("-")
    model = r.Local(
        P.WORK / f"runtime-Q-{slot}/inference.sock", folder, p["team_tokens"], p["model"], int(seed)
    )
    model.delivery_guard = True
    if group in ("DA", "D9"):
        book = ART / "G1" / ("astra-frozen.json" if group == "DA" else "9b-frozen.json")
        model.lessons = project(r.read(book), "G1")
    start = time.monotonic()
    public = r.base.public_task(r.CODE / p["panel"], iid)
    term = run(public, group if group == "S" else "D0", model, folder)
    assert term["tokens"] == model.used <= p["team_tokens"]
    r.write(
        folder / "arm.json",
        dict(group=group, seed=int(seed), seconds=time.monotonic() - start, logical=model.used),
    )


if __name__ == "__main__":
    main(*sys.argv[1:])
