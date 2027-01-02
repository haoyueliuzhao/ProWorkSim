"""Two-stage live collaboration pilot. Dispatch the second stage only on technical completeness."""

import os
import sys
import time
import json
import subprocess
import hashlib
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from native_v385 import ART, PLAN, r, P, pro, read, fixed, admit, fingerprint, grade
from panel_v386 import blocks, static, SEEDS, QUESTIONS

BASE = ART.parent / "local-v386"
LOCK = BASE / "protocol.json"
LIFE = 72 * 3600
ENGINE = (
    r.DATA
    / "runs/software-benchmark-v054/ref-venv/lib/python3.12/site-packages/vllm-0.32.0.dist-info/METADATA"
)


def freeze():
    orig = read(PLAN)
    assert all(x["ok"] for x in read(BASE / "sdk-three.json"))
    assert sum(q["bound"] for q in read(BASE / "replay.json").values()) == 96
    assert read(BASE / "reviews.json")["passed"] == 11
    seal = fingerprint()
    for f in [
        HERE,
        HERE.with_name("panel_v386.py"),
        HERE.with_name("serve_local_v318.py"),
        HERE.with_name("native_v347.py"),
        HERE.with_name("queue_local_v326.py"),
        PLAN,
    ]:
        seal["files"][str(f.relative_to(r.CODE))] = r.digest(f)
    cfg = {k: orig[k] for k in ["pro", "cap", "model", "api", "thinking", "cn"]}
    cfg.update(
        **seal,
        seeds=SEEDS,
        blocks=blocks(),
        fixed_parallel={code: static(code) for code in QUESTIONS},
        vllm="0.32.0",
        engine=r.digest(ENGINE),
        model_revision=P.MODELS["Q"]["revision"],
        context=131072,
        worker_temperature=1.0,
        osa_temperature=0.0,
        cache="isolated OSA, shared worker prefix",
        gpu_limit=5,
        stage_gate="All 16 have final run, concrete score and complete receipt links. Compare no task scores for progression.",
        idempotency="one original attempt per task/arm/seed; retry only transient infrastructure before inference or locked score in fresh output",
        endpoint="Official pass and explicit nonempty checkout delivery. Count all entries. P is exploratory on four tasks only.",
    )
    fixed(LOCK, cfg)


def journal(stage, iid, arm, state, **fields):
    key = hashlib.sha256(json.dumps([stage, iid, arm, r.digest(LOCK)]).encode()).hexdigest()
    folder = P.WORK / "lifecycle"
    folder.mkdir(exist_ok=True)
    with (folder / (key + ".jsonl")).open("a") as stream:
        stream.write(
            json.dumps(
                dict(
                    time=time.time(), key=key, stage=stage, task=iid, arm=arm, state=state, **fields
                )
            )
            + "\n"
        )
        stream.flush()
        os.fsync(stream.fileno())


def status(t):
    if t.get("declined") or t["termination"] in ("no_submission", "declined"):
        return "ABANDONED"
    if t.get("finished") and not t["empty_candidate"]:
        return "COMPLETED"
    return "BLOCKED" if t["termination"] in ("stuck", "budget") else "FAILED"


def transient(exc):
    return (
        isinstance(exc, BlockingIOError)
        or isinstance(exc, subprocess.CalledProcessError)
        and any(
            c in str(exc.stderr).lower()
            for c in (
                "temporarily unavailable",
                "connection reset by peer",
                "context deadline exceeded",
            )
        )
    )


def gate(cfg, folder):
    if (folder / "PAUSE").exists():
        return False
    for iid, arm in cfg["blocks"]["a"]:
        d = folder / "generation" / arm / iid
        score = folder / "scores" / arm / iid / "score.json"
        if not (d / "arm.json").exists() or not score.exists():
            return False
        t = read(d / "terminal.json")
        events = read(d / "timeline.json")
        if t["tokens"] > cfg["cap"] or type(read(score)["resolved"]) is not bool:
            return False
        if any(
            x["event_type"] == "partner_decision" and not x.get("graph_revision") for x in events
        ):
            return False
        if arm.startswith(("P-", "S-")) and any(
            x["event_type"] == "partner_decision" for x in events
        ):
            return False
        ids = {x["command_id"] for x in events if x["event_type"] == "command_run"}
        if len(ids) != len(list(d.glob("receipts/*/*.json"))):
            return False
        if any(x["event_type"] == "test_run" and x["command_id"] not in ids for x in events):
            return False
        if sum(x["tools"].count("terminal") for x in events if x["event_type"] == "action") != len(
            ids
        ):
            return False
    return True


def attempt(stage, op, iid, arm, slot, cfg):
    d = P.WORK / "generation" / arm / iid
    out = P.WORK / "scores" / arm / iid
    row = cfg["pro"][iid]
    if op == "score":
        if (out / "score.json").exists():
            return
        patch = read(d / "prediction.json")["model_patch"].encode()
        for attempt_id in range(2):
            dest = out if not attempt_id else out.with_name(out.name + ".retry")
            if (dest / "result.json").exists():
                result = read(dest / "result.json")
                assert result["patch_sha256"] == hashlib.sha256(patch).hexdigest()
            else:
                if dest.exists():
                    continue
                try:
                    result = grade(iid, row, patch, dest)
                except Exception as exc:
                    if attempt_id or not transient(exc):
                        raise
                    journal(stage, iid, arm, "BLOCKED", phase="score", retry=True)
                    continue
            r.write(out / "score.json", result)
            journal(
                stage,
                iid,
                arm,
                "COMPLETED" if result["resolved"] else "FAILED",
                phase="score",
                resolved=result["resolved"],
            )
            return
        raise RuntimeError("Incomplete earlier scoring attempts")
    assert op == "generate"
    if (d / "arm.json").exists():
        return
    if d.exists():
        raise RuntimeError("Existing attempt needs reconciliation. Do not resample.")
    from proworksim_coding.pool import run

    group, seed = arm.split("-")
    assert all(r.digest(pro.TASKS / iid / k) == v for k, v in row["hashes"].items())
    task = dict(
        pro.public(iid, row),
        restart=True,
        bounded_go=True,
        evidence_contract=True,
        recovery_v385=True,
        receipts386=True,
    )
    if group == "P":
        task["fixed386"] = cfg["fixed_parallel"][row["code"]]
    sock = P.WORK / f"runtime-Q-{slot}/inference.sock"
    start = time.monotonic()
    for attempt_id in range(2):
        model = r.Local(sock, d, cfg["cap"], cfg["model"], int(seed), isolated_osa=True)
        model.delivery_guard = True
        if group == "D+A":
            model.lessons = read(ART / "astra.json")
        try:
            term = run(task, {"P": "F3", "S": "S", "D+A": "D0", "D0": "D0"}[group], model, d)
            break
        except Exception as exc:
            if (
                attempt_id
                or not transient(exc)
                or model.used
                or any(d.glob("calls/*/*/request.json"))
            ):
                raise
            if d.exists():
                d.rename(d.with_name(d.name + ".preflight"))
            journal(stage, iid, arm, "BLOCKED", phase="generate", retry=True)
    assert term["tokens"] == model.used <= cfg["cap"]
    r.write(
        d / "arm.json",
        dict(
            group=group,
            seed=int(seed),
            slot=slot,
            seconds=time.monotonic() - start,
            logical=model.used,
        ),
    )
    journal(
        stage,
        iid,
        arm,
        status(term),
        phase="generate",
        termination=term["termination"],
        tokens=model.used,
    )


def main(stage, op, *args):
    assert os.getuid() and stage in ("a", "b")
    os.umask(0o077)
    if op == "bootcheck":
        return print("isolated interpreter ready")
    if op == "freeze":
        return freeze()
    cfg = read(LOCK)
    mode = "386" + stage + "1"
    r.configure("v" + mode, HERE)
    P.ROOT = P.host.ROOT = r.DATA
    P.RUN = r.base.RUN
    P.entry = lambda: [str(HERE), stage]
    ipc = r.DATA / "runs" / ("q86" + stage + "1")
    if op == "serve":
        P.resources.WORK = ipc / "local-v326r1"
        return r.serve("v353", *args, probe_timeout=60)
    if op in ("launch", "generate", "score"):
        for root, k in [(r.CODE, "files"), (r.CACHE / "src/asyncode-sdk", "sdk_files")]:
            for path, checksum in cfg[k].items():
                if r.digest(root / path) != checksum:
                    raise ValueError(path)
        assert r.digest(ENGINE) == cfg["engine"]
    if op == "launch":
        assert not P.WORK.exists()
        if stage == "b":
            first = r.DATA / "runs/local-v386a1"
            assert (
                (first / "released").exists()
                and read(first / "admission.json")["ok"]
                and not (first / "PAUSE").exists()
            )
        ipc.mkdir()
        (ipc / "local-v353").symlink_to(P.WORK, target_is_directory=True)
        return P.launch(lifetime=LIFE)
    if op in ("queue", "generate") and Path(sys.executable) != r.PY:
        os.execv(str(r.PY), [str(r.PY), *P.entry(), op, *args])
    if op == "queue":
        P.queue(
            dict(jobs=cfg["blocks"][stage], durable386=True),
            admission=admit,
            capacity_check=r.capacity,
            lifetime=LIFE - 600,
            max_cards=4 if stage == "a" else 5,
            pin_tasks=True,
        )
        (P.WORK / "released").touch()
        if stage == "a":
            ok = gate(cfg, P.WORK)
            r.write(P.WORK / "admission.json", dict(ok=ok))
            if ok:
                subprocess.run(
                    ["/usr/bin/python3", str(HERE), "b", "launch"], check=True, cwd=r.DATA
                )
        return
    iid, arm, slot = args
    assert [iid, arm] in cfg["blocks"][stage]
    journal(stage, iid, arm, "RUNNING", phase=op, slot=slot)
    try:
        attempt(stage, op, iid, arm, slot, cfg)
    except Exception as exc:
        journal(stage, iid, arm, "CRASHED", phase=op, error=type(exc).__name__)
        raise


if __name__ == "__main__":
    main(*sys.argv[1:])
