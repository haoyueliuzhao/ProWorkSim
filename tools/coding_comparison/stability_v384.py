"""Paired within-replica reproducibility test. No workers, scores or outside API."""

from pathlib import Path
import sys, json, os, time, random, hashlib
from concurrent.futures import ThreadPoolExecutor
from itertools import product

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from native_v376 import P, r, read
from native_v347 import devices, reserved

ART = r.CODE / "artifacts/local-v384"
DATA = r.DATA / "runs"
BASE = DATA / "local-v383r/generation/OSA"
PLAN = ART / "stability.json"
TASKS = ["Z31", "Z32", "Z33", "Z34"]


def sha(obj):
    return hashlib.sha256(
        json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()


def request(q):
    return read(BASE / (q + "1B") / "sent.json")


def schedule():
    rng = random.Random(384)
    blocks = {}
    for i, q in enumerate(TASKS):
        trio = [TASKS[(i + j) % 4] for j in range(3)]
        waves = []

        def wave(temp, isolated, mode, rep, tasks):
            rows = []
            for task in tasks:
                key = f"{q}-{len(waves):02}-{task}"
                body = request(task)
                assert body["temperature"] == 1.0 and body["seed"] == 38301
                body["temperature"] = float(temp)
                if isolated:
                    body["cache_salt"] = "v384-" + key
                rows.append(dict(key=key, source=task, target=q == task, sha=sha(body)))
            waves.append(dict(temp=temp, isolated=isolated, mode=mode, rep=rep, rows=rows))

        wave(1, False, "prime", 0, trio)
        # Rotate the position of the measured request; only background inputs differ.
        for rep in range(3):
            cells = list(product([0, 1], [False, True], ["serial", "mixed"]))
            rng.shuffle(cells)
            for temp, isolated, mode in cells:
                wave(temp, isolated, mode, rep, trio[rep:] + trio[:rep] if mode == "mixed" else [q])
        blocks[q] = waves
    return dict(
        primary="Identical valid operation and arguments ignoring reason across all three target repeats per cell. Invalid triplets never count as stable. Compare exact text separately.",
        blocks=blocks,
    )


def call(folder, sock, cell, x):
    body = request(x["source"])
    body["temperature"] = float(cell["temp"])
    if cell["isolated"]:
        body["cache_salt"] = "v384-" + x["key"]
    assert sha(body) == x["sha"]
    d = folder / x["key"]
    d.mkdir()
    r.write(d / "sent.json", body)
    start = time.monotonic()
    res = r.Local(sock, d).post("/v1/chat/completions", body)
    end = time.monotonic()
    r.write(d / "response.json", res)
    r.write(d / "done.json", dict(start=start, end=end, request=res["id"], usage=res["usage"]))


def run(op, *args):
    assert os.getuid()
    os.umask(0o077)
    r.configure("v384m", HERE)
    P.ROOT = P.host.ROOT = r.DATA
    P.RUN = r.base.RUN
    P.entry = lambda: [str(HERE)]
    ipc = DATA / "q84m"
    if op == "freeze":
        ART.mkdir(exist_ok=True)
        assert not PLAN.exists()
        return r.write(PLAN, schedule())
    assert read(PLAN) == schedule()
    cfg = read(PLAN)["blocks"]
    bind = dict(script=r.digest(HERE), plan=r.digest(PLAN))
    if op == "launch":
        assert (DATA / "local-v383r/released").exists() and not P.WORK.exists()
        ipc.mkdir()
        (ipc / "local-v353").symlink_to(P.WORK, target_is_directory=True)
        P.WORK.mkdir(mode=0o700)
        (DATA / P.LABEL).symlink_to(P.WORK, target_is_directory=True)
        r.write(P.WORK / "binding.json", bind)
        return print(
            P.host.unit_start(
                P.UNIT + ".service", ["/usr/bin/python3", str(HERE), "queue"], 650, 24, 7200
            )
        )
    assert read(P.WORK / "binding.json") == bind
    if op == "serve":
        P.resources.WORK = ipc / "local-v326r1"
        return r.serve("v353", *args, probe_timeout=60)
    if op == "queue":

        def admit(units):
            mem = devices(timeout=45)
            used = reserved() | {u["card"] for u in units.values()}
            return sorted(
                [i for i in mem if i not in used and mem[i][0] >= 43213], key=lambda i: -mem[i][0]
            )[: 4 - len(units)]

        P.JOBS_PER_CARD = 1
        P.queue(
            dict(jobs=[[k, "probe"] for k in cfg]),
            decision_summary=lambda p: None,
            admission=admit,
            capacity_check=r.capacity,
            lifetime=6800,
            max_cards=4,
        )
        (P.WORK / "released").touch()
        return
    q, kind, slot = args
    assert op == "generate" and kind == "probe"
    folder = P.WORK / q
    folder.mkdir()
    sock = P.WORK / f"runtime-Q-{slot}/inference.sock"
    r.write(folder / "slot.json", dict(slot=slot))
    with ThreadPoolExecutor(3) as pool:
        for cell in cfg[q]:
            jobs = [pool.submit(call, folder, sock, cell, x) for x in cell["rows"]]
            for job in jobs:
                job.result()


if __name__ == "__main__":
    run(*sys.argv[1:])
