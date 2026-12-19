"""v335 native transfer amendment. Only never-inferred S slots can be claimed."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from io import BytesIO
import fcntl
import json
import os
import subprocess
import sys
import tarfile
import time

SELF = Path(__file__).resolve()
sys.path.insert(0, str(SELF.parent))
import run_local_v335 as run  # noqa: E402
import queue_v335 as batch  # noqa: E402

q = batch.q
WORK = run.WORK
folder0 = run.folder
log = batch.log
ARM = "Q-S"


def folder(seed):
    d = folder0(seed)
    return d.with_name(d.name + "-native")


def readable(docker):
    def copy(*args, **kwargs):
        if args[0] == "cp" and args[2].endswith(":/tmp/pws/task.json"):
            src = Path(args[1])
            if src.name != "task.json" or not src.resolve().is_relative_to(WORK):
                raise ValueError("Foreign task")
            data = src.read_bytes()
            item = tarfile.TarInfo("task.json")
            item.size = len(data)
            item.mode = 0o644
            buf = BytesIO()
            with tarfile.open(fileobj=buf, mode="w") as ar:
                ar.addfile(item, BytesIO(data))
            uid = args[2].split(":")[0]
            result = docker("cp", "-", uid + ":/tmp/pws/", input=buf.getvalue())
            if docker("exec", uid, "cat", "/tmp/pws/task.json") != data:
                raise ValueError("Invalid native task upload")
            return result
        return docker(*args, **kwargs)

    return copy


def route(plan):
    jobs = []
    for seed, tasks in [(318, plan["primary"]), (319, plan["secondary"])]:
        gen = folder(seed)
        for d in (gen, gen.parents[1] / "scores" / gen.name):
            dest = WORK / (d.parent.name + "-native-" + str(seed))
            dest.mkdir(exist_ok=True)
            if not d.is_symlink():
                d.symlink_to(dest, target_is_directory=True)
            if d.resolve() != dest:
                raise ValueError("Unexpected native storage")
        for key in ("scratch", "logs"):
            (gen / key).mkdir(exist_ok=True)
        for iid in tasks:
            first = folder0(seed) / ARM / iid
            if (gen / ARM / iid).exists():
                continue
            try:
                first.mkdir(parents=True)
            except FileExistsError:
                pass
            else:
                (first / "generation-status.json").write_text(
                    json.dumps(dict(status="delegated_to_native", instance_id=iid, condition=ARM))
                )
            if not (first / "generation-status.json").exists():
                raise RuntimeError("Unknown first attempt")
            x = run.read(first / "generation-status.json")
            if (
                (x["instance_id"], x["condition"]) != (iid, ARM)
                or (first / "local-calls.json").exists()
                or (first / "episode/api").exists()
            ):
                raise RuntimeError("Consumed or foreign task")
            if (
                x["status"] == "technical_unknown"
                and x.get("logical_tokens") == 0
                and "Permission denied: '/tmp/pws/task.json'" in (first / "worker.log").read_text()
            ):
                reason = "task_upload_pre_inference"
            elif x["status"] == "delegated_to_native" and not (first / "started.json").exists():
                reason = "unstarted"
            else:
                raise RuntimeError("Not eligible for transfer repair")
            jobs.append((iid, seed))
            log("native_route", job=f"{seed}/{ARM}/{iid}", reason=reason)
    return jobs


def fourth():
    q.WORK = WORK
    q.VERSION = "v333r5"
    held = {
        x["card"]
        for x in map(json.loads, (WORK / "events.jsonl").read_text().splitlines())
        if x["event"] == "warming" and x["slot"] != 3
    }
    if len(held) != 3:
        raise ValueError("Unexpected main batch size")
    while not batch.STOP.exists():
        if not batch.previous() and q.host_ok(4):
            card = next((i for i in q.sample(True) if i not in held), None)
            if card is not None:
                name = "proworksim-v335-q3.service"
                uid = q.unit_start(
                    name, [*q.LAUNCH, str(batch.SELF), "serve", str(card), "3"], 600, 48, 172800
                )
                log("warming", slot=3, card=card, unit=name, identity=uid)
                return name, uid
        time.sleep(20)
    raise RuntimeError("Paused")


def qualified(unit):
    path = WORK / "runtime-Q-3/service.log"
    for _ in range(240):
        if not batch.alive(unit) or batch.STOP.exists():
            break
        text = path.read_text(errors="replace") if path.exists() else ""
        if "Application startup complete" in text:
            kv = batch.profile.cache_capacity(text)
            count = batch.profile.concurrency([kv])[0]
            with (WORK / "probe-3.log").open("ab") as f:
                subprocess.run(
                    [*q.LAUNCH, str(batch.HERE), "probe", "3"], stdout=f, stderr=f, check=True
                )
            log("native_admitted", slot=3, kv=kv, lanes=count)
            return count
        time.sleep(4)
    raise RuntimeError("Native replica unavailable")


def coordinate():
    jobs = route(run.verify())
    if not jobs:
        return
    q.WORK = WORK
    q.VERSION = "v333r5"
    run.folder = folder
    run.HERE = SELF

    def process(job, slot):
        iid, seed = job
        key = f"{seed}/{ARM}/{iid}"
        dest = folder(seed) / ARM / iid
        try:
            while not q.host_ok(4) and not batch.STOP.exists():
                time.sleep(10)
            if batch.STOP.exists() or dest.exists():
                return
            log("native_dispatch", job=key, slot=slot)
            run.invoke("worker", iid, ARM, seed, slot)
            x = run.read(dest / "generation-status.json")
            log(
                "native_generation",
                job=key,
                status=x["status"],
                tokens=x.get("logical_tokens"),
                error=x.get("error"),
            )
            if x["status"] == "closed":
                with grade_lock:
                    run.invoke("score", iid, ARM, seed, slot)
                    log(
                        "native_graded",
                        job=key,
                        passed=run.read(dest / "endpoints.json")["code"]["resolved"],
                    )
        except Exception as exc:
            log("native_error", job=key, error=repr(exc)[:250])

    import threading

    grade_lock = threading.Lock()
    # A completed S run already proves native transport. Never replay it or
    # rely on the availability of a main replica during a queue recovery.
    proved = any(
        (folder(seed) / ARM / task / "endpoints.json").is_file()
        for seed, key in [(318, "primary"), (319, "secondary")]
        for task in run.read(run.PLAN)[key]
    )
    with ThreadPoolExecutor(1) as single:
        if not proved:
            first = jobs.pop(0)
            canary = single.submit(process, first, 0)
            path = folder(first[1]) / ARM / first[0] / "local-calls.json"
            while not path.exists() and not canary.done() and not batch.STOP.exists():
                time.sleep(4)
            if not path.exists():
                raise RuntimeError("No native model receipt")
        if jobs:
            unit = fourth()
            try:
                with ThreadPoolExecutor(qualified(unit)) as workers:
                    list(workers.map(lambda j: process(j, 3), jobs))
            finally:
                batch.release(unit)
    log("native_finished")
    subprocess.run(
        [sys.executable, str(SELF.with_name("audit_v335.py")), str(WORK / "native-snapshot")],
        check=True,
    )


def main():
    os.umask(0o077)
    if os.getuid() == 0:
        raise RuntimeError("Requires ordinary user")
    if sys.argv[1:] == ["launch"]:
        print(
            q.unit_start(
                "proworksim-v335-native.service",
                ["/usr/bin/python3", str(SELF), "queue"],
                900,
                36,
                172800,
            )
        )
    elif sys.argv[1:] == ["queue"]:
        with (WORK / "native.lock").open("a") as f:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            coordinate()
    else:
        if len(sys.argv) != 6 or sys.argv[3] != ARM:
            raise ValueError("Native arm only")
        run.HERE = SELF
        run.folder = folder
        if sys.argv[1] == "worker":
            import run_verified25

            run_verified25.docker = readable(run_verified25.docker)
        run.main()


if __name__ == "__main__":
    main()
