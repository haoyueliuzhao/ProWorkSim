"""Post-repair launch: one missing cell, one separate diagnostic, all untouched B jobs."""

import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from native_v358r2 import runner as r, ART  # noqa: E402

P = r.pilot
PROFILE = "v358r2fix"
ROOT = r.DATA / "runs"
ORIGINAL = ROOT / "local-v358r2a"
IPC = ROOT / "vr5"
MANIFEST = ART.parent / "local-v358r2fix" / "plan.json"
RESTORE = ("sympy__sympy-19495", "D")
DIAGNOSTIC = ("sympy__sympy-17139", "C")


def inventory(a, b):
    if (ROOT / "local-v358r2b").exists() or (ORIGINAL / "phase-complete.json").exists():
        raise ValueError("old handoff already started")
    result = r.read(ORIGINAL / "metrics.json")
    retained = []
    for x in result["rows"]:
        job = (x["task"], x["arm"])
        d = ORIGINAL / "generation" / job[1] / job[0]
        if job == RESTORE:
            if (
                x["terminal"]
                or x["code"] is not None
                or (d / "prediction.json").exists()
                or (d / "boundary.json").exists()
            ):
                raise ValueError("inspect existing attempt")
            if r.read(d / "interruption.json")["error"] != "KeyError":
                raise ValueError("unrelated interruption")
        else:
            if not x["tokens_match"] or type(x["code"]) is not bool:
                raise ValueError("unexpected incomplete cell")
            retained.append(list(job))
            if job == DIAGNOSTIC and r.read(d / "terminal.json")["termination"] != "stuck":
                raise ValueError("unexpected SDK result")
    if sorted(retained + [list(RESTORE)]) != sorted(a["jobs"]) or list(DIAGNOSTIC) not in retained:
        raise ValueError("A roster changed")
    jobs = [list(RESTORE), list(DIAGNOSTIC)] + b["jobs"]
    if len(jobs) != 14 or len(set(map(tuple, jobs))) != 14 or set(a["tasks"]) & set(b["tasks"]):
        raise ValueError("overlap")
    return dict(
        jobs=jobs,
        retained=retained,
        original_metrics=r.digest(ORIGINAL / "metrics.json"),
        original_interrupted_tokens=r.read(
            ORIGINAL / "generation" / RESTORE[1] / RESTORE[0] / "interruption.json"
        )["tokens"],
    )


def freeze(a, b):
    if MANIFEST.exists():
        raise FileExistsError(MANIFEST)
    for key in (
        "model",
        "revision",
        "context",
        "seed",
        "thinking",
        "team_tokens",
        "delivery_guard",
        "max_cards",
        "sdk_files",
    ):
        if a[key] != b[key]:
            raise ValueError(key)
    src = MANIFEST.parent / "sdk.json"
    if [x["delivery"] for x in r.read(src)["controls"]] != ["DELIVERED", "DELIVERY_BLOCKED"]:
        raise ValueError("SDK controls")
    files = {**a["files"], **b["files"]}
    delta = {n: r.digest(r.CODE / n) for n, v in files.items() if r.digest(r.CODE / n) != v}
    if set(delta) != {
        "src/proworksim_coding/linked_views.py",
        "src/proworksim_coding/continuation.py",
    }:
        raise ValueError(delta.keys())
    for path in (HERE, HERE.with_name("check_v358r2fix.py"), ART / "a.json", ART / "b.json", src):
        delta[str(path.relative_to(r.CODE))] = r.digest(path)
    r.write(
        MANIFEST,
        dict(
            profile=PROFILE,
            **inventory(a, b),
            files=delta,
            recovery=RESTORE,
            diagnostic=DIAGNOSTIC,
            policy="Retain all nine scored cells. Independent replacement for interrupted D only. C repeat is diagnostic only. B runs independently in original order.",
        ),
    )


def preflight(plan, panels):
    docker = ROOT / "software-panel-v053/docker"
    cmd = ["docker", "-H", "unix://" + str(docker / "docker.sock")]
    identity = subprocess.check_output(
        cmd + ["info", "--format", "{{.ID}}"], text=True, timeout=15
    ).strip()
    if identity != r.read(docker / "isolation-receipt.json")["ID"]:
        raise RuntimeError("wrong engine")
    jobs = {i for i, _ in plan["jobs"]}
    images = {
        row[k]
        for p in panels
        for row in r.read(r.CODE / p["panel"])["rows"]
        if row["instance_id"] in jobs
        for k in ("image_name", "actor_image")
    }
    subprocess.run(
        cmd + ["image", "inspect", "--format", "{{.Id}}", *sorted(images)],
        timeout=40,
        check=True,
        stdout=subprocess.DEVNULL,
    )


def publish(work, a, b, plan):
    diagnostic = dict(a, tasks=[DIAGNOSTIC[0]], arms={"C": a["arms"]["C"]}, jobs=[list(DIAGNOSTIC)])
    for label, panel in (("b", b), ("a", a), ("diagnostic", diagnostic)):
        try:
            folder = work / label
            for iid, arm in panel["jobs"]:
                src = ORIGINAL if label == "a" and [iid, arm] in plan["retained"] else work
                for section in ("generation", "scores"):
                    path = folder / section / arm / iid
                    path.parent.mkdir(parents=True, exist_ok=True)
                    source = src / section / arm / iid
                    if source.exists():
                        path.symlink_to(source.resolve(), target_is_directory=True)
            metrics = r.report(folder, panel, publish=True)
            for x in metrics["rows"]:
                x["origin"] = (
                    "v358r2a"
                    if label == "a" and [x["task"], x["arm"]] in plan["retained"]
                    else PROFILE
                )
            r.write(folder / "metrics.json", metrics)
            P.log("panel_report", panel=label)
        except Exception as exc:
            P.log("report_error", panel=label, reason=repr(exc)[:240])


def main(op, *args):
    if not os.getuid() or not ORIGINAL.is_dir():
        raise ValueError("ordinary user in data checkout required")
    os.umask(0o077)
    a, b = (r.read(ART / (k + ".json")) for k in "ab")
    if op == "freeze":
        return freeze(a, b)
    plan = r.read(MANIFEST)
    for name, h in {**a["files"], **b["files"], **plan["files"]}.items():
        if r.digest(r.CODE / name) != h:
            raise ValueError(name)
    for name, h in b["sdk_files"].items():
        if r.digest(r.CACHE / "src/asyncode-sdk" / name) != h:
            raise ValueError(name)
    r.configure(PROFILE, HERE)
    P.ROOT = P.host.ROOT = r.DATA
    P.RUN = r.base.RUN
    if op == "launch":
        if any(plan[k] != v for k, v in inventory(a, b).items()):
            raise RuntimeError("inputs changed")
        preflight(plan, (a, b))
        IPC.mkdir()
        (IPC / "local-v353").symlink_to(P.WORK, target_is_directory=True)
        return P.launch(lifetime=r.LIFE)
    if op == "queue":
        (P.WORK / "started").touch(exist_ok=False)
        P.queue(
            plan,
            admission=r.admit,
            capacity_check=r.capacity,
            lifetime=r.LIFE - 300,
            max_cards=r.MAX_CARDS,
        )
        return publish(P.WORK, a, b, plan)
    if op == "serve":
        P.resources.WORK = IPC / "local-v326r1"
        if (IPC / "local-v353").resolve() != P.WORK.resolve():
            raise ValueError("wrong socket")
        return r.serve("v353", *args, probe_timeout=60)
    iid, arm, slot = args
    if [iid, arm] not in plan["jobs"]:
        raise ValueError("outside manifest")
    panel = b if [iid, arm] in b["jobs"] else a
    if op == "score":
        return r.scorer().score(iid, arm, P.LABEL, P.LABEL, frozen_panel=r.CODE / panel["panel"])
    if op != "generate":
        raise ValueError(op)
    if Path(sys.executable) != r.PY:
        os.execv(str(r.PY), [str(r.PY), str(HERE), op, *args])
    r.generate(dict(panel, profile=PROFILE), iid, arm, slot)


if __name__ == "__main__":
    main(*sys.argv[1:])
