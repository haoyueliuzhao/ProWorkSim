"""v358r1a recovery after host outage. Original cells are never overwritten."""

import json
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from native_v358r1 import ART, old  # noqa: E402

PROFILE = "v358r1recover"
ROOT = old.DATA / "runs"
ORIGINAL = ROOT / "local-v358r1a"
IPC = ROOT / "vrr"
MANIFEST = ART / "recovery.json"
PILOT = old.pilot
READ = old.read
FAILED = {("matplotlib__matplotlib-25479", arm) for arm in "CD"} | {("sympy__sympy-19495", "D")}


def inventory(plan):
    retry, keep, evidence = [], [], []
    for iid, arm in plan["jobs"]:
        d = ORIGINAL / "generation" / arm / iid
        score = ORIGINAL / "scores" / arm / iid / "score.json"
        terminal = d / "terminal.json"
        incident = d / "interruption.json"
        if (iid, arm) not in FAILED:
            if incident.exists() or type(READ(score)["resolved"]) is not bool:
                raise RuntimeError("incomplete retained cell")
            keep.append(
                dict(job=[iid, arm], terminal=old.digest(terminal), score=old.digest(score))
            )
            continue
        if any(p.exists() for p in (score, terminal, d / "boundary.json", d / "prediction.json")):
            raise RuntimeError("review saved candidate or recoverable boundary before proceeding")
        log = (ORIGINAL / f"{iid}-{arm}-generate.log").read_text()
        if 'self.post("/v1/chat/completions"' not in log or "TimeoutError: timed out" not in log:
            raise RuntimeError("unrelated failure")
        stopped = READ(incident)
        if READ(d / "timeline.json")[-1]["status"] != "INTERRUPTED":
            raise RuntimeError("not interrupted")
        requests = list(d.glob("calls/*/*/request.json"))
        responses = list(d.glob("calls/*/*/response.json"))
        known = sum(READ(f)["usage"]["total_tokens"] for f in responses)
        retry.append([iid, arm])
        evidence.append(
            dict(
                job=[iid, arm],
                known_tokens=known,
                unanswered=len(requests) - len(responses),
                unresolved_hold=stopped["tokens"] - known,
                timeline=old.digest(d / "timeline.json"),
                interruption=old.digest(incident),
            )
        )
    if set(map(tuple, retry)) != FAILED or len(retry) != 3 or len(keep) != 7:
        raise RuntimeError("unexpected original roster")
    return dict(
        profile=PROFILE,
        jobs=retry,
        retained=keep,
        interruptions=evidence,
        source=old.digest(HERE),
        plans={k: old.digest(ART / f"{k}.json") for k in "ab"},
        policy="One independent start per interrupted cell. No retry of a graded cell. No best-of selection.",
    )


def verify():
    if os.getuid() == 0 or not ORIGINAL.is_dir():
        raise RuntimeError("ordinary user and original data directory required")
    for k in "ab":
        plan = READ(ART / f"{k}.json")
        for base, key in [(old.CODE, "files"), (old.CACHE / "src/asyncode-sdk", "sdk_files")]:
            for path, expected in plan[key].items():
                if old.digest(base / path) != expected:
                    raise RuntimeError(path)
    return READ(ART / "a.json")


def preflight():
    docker = ROOT / "software-panel-v053/docker"
    cmd = ["docker", "-H", "unix://" + str(docker / "docker.sock")]
    info = json.loads(subprocess.check_output(cmd + ["info", "--format", "{{json .}}"], timeout=20))
    if (
        info["ID"] != READ(docker / "isolation-receipt.json")["ID"]
        or info["DockerRootDir"] != str(docker / "data")
        or info["Containerd"]["Address"] != str(docker / "containerd.sock")
    ):
        raise RuntimeError("unexpected daemon")
    images = set()
    for k in "ab":
        plan = READ(ART / f"{k}.json")
        for row in READ(old.CODE / plan["panel"])["rows"]:
            if row["instance_id"] in plan["tasks"] and (
                k == "b" or any(row["instance_id"] == i for i, _ in FAILED)
            ):
                images.update([row["actor_image"], row["image_name"]])
    subprocess.run(
        cmd + ["image", "inspect", "--format", "{{.Id}}", *sorted(images)],
        timeout=50,
        check=True,
        stdout=subprocess.DEVNULL,
    )
    print("Dedicated engine ready.", len(images), "image references available.")


def merge(plan, manifest):
    for row in manifest["retained"]:
        iid, arm = row["job"]
        for name in ("generation", "scores"):
            dst = PILOT.WORK / name / arm / iid
            dst.parent.mkdir(exist_ok=True)
            dst.symlink_to(
                (ORIGINAL / name / arm / iid).resolve(strict=True), target_is_directory=True
            )
    result = old.report(PILOT.WORK, plan, publish=True)
    for row in result["rows"]:
        row["origin"] = PROFILE if (row["task"], row["arm"]) in FAILED else "v358r1a"
    result["excluded_interrupted_attempts"] = manifest["interruptions"]
    old.write(PILOT.WORK / "metrics.json", result)
    if (PILOT.WORK / "PAUSE").exists() or not all(
        r["terminal"] and r["tokens_match"] and type(r["code"]) is bool for r in result["rows"]
    ):
        return PILOT.log("review_before_next_phase")
    # The old B entry only checks the gate file. Point it at the *combined* record.
    record = PILOT.WORK / "phase-complete.json"
    old.write(
        record,
        dict(
            groups=result["groups"],
            recovery=PROFILE,
            metrics=str(PILOT.WORK / "metrics.json"),
            source=old.digest(MANIFEST),
        ),
    )
    (ORIGINAL / "phase-complete.json").symlink_to(record)
    PILOT.log("combined_complete", recovered=3, retained=7)
    subprocess.run(
        ["/usr/bin/python3", str(HERE.with_name("native_v358r1b.py")), "launch"], check=True
    )
    PILOT.log("phase_b_launched")


def main(op, *args):
    os.umask(0o077)
    plan = verify()
    if op == "freeze":
        with MANIFEST.open("x") as f:
            json.dump(inventory(plan), f, indent=2)
            f.write("\n")
        return
    manifest = READ(MANIFEST)
    if manifest["source"] != old.digest(HERE) or any(
        old.digest(ART / f"{k}.json") != v for k, v in manifest["plans"].items()
    ):
        raise RuntimeError("frozen manifest drift")
    old.configure(PROFILE, HERE)
    PILOT.ROOT = PILOT.host.ROOT = old.DATA
    PILOT.RUN = old.base.RUN
    if op == "launch":
        if (
            manifest != inventory(plan)
            or (ROOT / "local-v358r1b").exists()
            or (ORIGINAL / "phase-complete.json").exists()
        ):
            raise RuntimeError("changed or completed jobs")
        preflight()
        IPC.mkdir()
        (IPC / "local-v353").symlink_to(PILOT.WORK, target_is_directory=True)
        return PILOT.launch(lifetime=old.LIFE)
    if op == "queue":
        (PILOT.WORK / "started").touch(exist_ok=False)
        PILOT.queue(
            dict(plan, jobs=manifest["jobs"]),
            admission=old.admit,
            capacity_check=old.capacity,
            lifetime=old.LIFE - 300,
            max_cards=old.MAX_CARDS,
        )
        return merge(plan, manifest)
    if op == "serve":
        PILOT.resources.WORK = IPC / "local-v326r1"
        if (IPC / "local-v353").resolve() != PILOT.WORK.resolve():
            raise RuntimeError("wrong socket path")
        return old.serve("v353", *args, probe_timeout=60)
    iid, arm, slot = args
    if [iid, arm] not in manifest["jobs"]:
        raise ValueError("outside recovery")
    if op == "score":
        return old.scorer().score(
            iid, arm, PILOT.LABEL, PILOT.LABEL, frozen_panel=old.CODE / plan["panel"]
        )
    if op != "generate":
        raise ValueError(op)
    if Path(sys.executable) != old.PY:
        os.execv(str(old.PY), [str(old.PY), str(HERE), op, *args])
    old.generate(dict(plan, profile=PROFILE), iid, arm, slot)


if __name__ == "__main__":
    main(*sys.argv[1:])
