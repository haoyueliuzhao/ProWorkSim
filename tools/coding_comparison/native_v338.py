"""Six paired native development tasks. Each branch has its own SDK sessions and budget."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import traceback
from queue import Queue, Empty
from concurrent.futures import ThreadPoolExecutor

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE.parent), str(ROOT / "src")]
from launch_v338 import WORK, LABEL, ART, host
from proworksim_coding.actor import public_task
from proworksim_coding.model import Local, DEFAULT_MODEL

TASKS = (
    "pydata__xarray-4687",
    "scikit-learn__scikit-learn-14894",
    "pytest-dev__pytest-5809",
    "sympy__sympy-13798",
    "sphinx-doc__sphinx-7462",
    "matplotlib__matplotlib-23299",
)
PANEL = ROOT / "artifacts/local-v335/protocol.json"
PLAN = ART / "protocol.json"
ARMS = ("K1", "K0", "S")


def read(p):
    return json.loads(p.read_bytes())


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def write(p, data):
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    tmp.replace(p)


def freeze():
    if PLAN.exists():
        raise FileExistsError(PLAN)
    rows = {}
    for iid in TASKS:
        task = public_task(PANEL, iid)
        controls = {
            r["control"]: r["result"]["resolved"]
            for r in read(PANEL.with_name("controls.json"))
            if r["task"] == iid
        }
        if controls != dict(gold=True, empty=False):
            raise RuntimeError(f"Unqualified environment {iid}")
        rows[iid] = dict(
            base=task["base_tree"],
            head=task["actor_head"],
            actor=task["actor_image"],
            public_sha256=hashlib.sha256(task["issue"].encode()).hexdigest(),
            controls=controls,
        )
    ART.mkdir(exist_ok=True)
    files = [
        *sorted((ROOT / "src/proworksim_coding").glob("*.py")),
        HERE,
        PANEL,
        PANEL.with_name("controls.json"),
        ART / "sdk-control.json",
        *[
            HERE.with_name(p + ".py")
            for p in (
                "launch_v338",
                "serve_local_v318",
                "submission_parser_v320",
                "score_verified25",
                "prepare_v335",
                "verified_test_integrity",
                "score_transport_local_v318",
            )
        ],
    ]
    write(
        PLAN,
        dict(
            tasks=rows,
            arms=list(ARMS),
            model=DEFAULT_MODEL,
            revision=read(PANEL)["revision"],
            seed=318,
            team_limit=5000000,
            context=131072,
            thinking=True,
            worker_output=32768,
            attempts_per_arm=1,
            osa=False,
            experience=False,
            private_analysis=dict(
                arm="K1", after_sdk_step=1, max_output_per_member=4096, charged_to_team=True
            ),
            selection="reused development tasks in six repositories, no previous traces in prompt",
            outcomes=[
                "official resolved",
                "integrator finish AND resolved",
                "new supported evidence",
                "recipient input",
                "action change",
                "final candidate conversion",
                "total input + output",
            ],
            advance="manual review only after complete paired scoring and verified new evidence without clear outcome harm",
            source={str(f.relative_to(ROOT)): digest(f) for f in files},
        ),
    )


def ready(slot):
    # A tokenizer-only preflight includes a tool schema like the real SDK.
    model = Local(WORK / f"runtime-Q-{slot}/inference.sock", WORK)
    probe = dict(
        model=model.model,
        chat_template_kwargs=dict(enable_thinking=True),
        messages=[dict(role="user", content="Check isolated model input.")],
        tools=[
            dict(
                type="function",
                function=dict(
                    name="finish",
                    description="End",
                    parameters=dict(
                        type="object",
                        properties=dict(message=dict(type="string")),
                        required=["message"],
                    ),
                ),
            )
        ],
    )
    if model.post("/tokenize", probe)["count"] <= 0:
        raise RuntimeError("Empty prompt")


def grade(arm, iid):
    from prepare_v335 import install_scorer

    sc = install_scorer()
    sc.score(iid, arm, LABEL, LABEL, frozen_panel=PANEL)


def worker(arm, iid, slot, plan):
    from proworksim_coding.team import run

    dst = WORK / "generation" / arm / iid
    task = public_task(PANEL, iid)
    assert hashlib.sha256(task["issue"].encode()).hexdigest() == plan["tasks"][iid]["public_sha256"]
    model = Local(
        WORK / f"runtime-Q-{slot}/inference.sock",
        dst,
        plan["team_limit"],
        plan["model"],
        plan["seed"],
    )
    result = run(task, arm, model, dst)
    write(dst / "terminal.json", result)


def queue(slots):
    ready_slots = {}
    for i, capacity in slots.items():
        try:
            ready(i)
            ready_slots[i] = min(3, max(1, capacity))
        except Exception:
            traceback.print_exc()
            (WORK / f"idle-{i}").touch()
    if not ready_slots:
        raise RuntimeError("No compatible socket")
    pending = Queue()
    for iid in TASKS:
        for arm in ARMS:
            pending.put((arm, iid))

    def event(arm, iid, phase, slot, **kw):
        obj = dict(time=time.time(), arm=arm, task=iid, phase=phase, slot=slot, **kw)
        with (WORK / "progress.jsonl").open("a") as out:
            out.write(json.dumps(obj) + "\n")
        print(obj, flush=True)

    def do(arm, iid, phase, slot):
        launch = host.LAUNCH if phase == "score" else ["/usr/bin/python3"]
        event(arm, iid, phase, slot)
        try:
            with (WORK / f"{iid}-{arm}-{phase}.log").open("xb") as out:
                rc = subprocess.run(
                    [*launch, str(HERE), phase, arm, iid, slot], cwd=ROOT, stdout=out, stderr=out
                ).returncode
        except Exception:
            traceback.print_exc()
            rc = -1
        event(arm, iid, phase + "_end", slot, return_code=rc)
        return rc

    with ThreadPoolExecutor(2) as scoring:

        def lane(slot):
            while not (WORK / "PAUSE").exists():
                try:
                    arm, iid = pending.get_nowait()
                except Empty:
                    return
                if do(arm, iid, "generate", slot) == 0:
                    scoring.submit(do, arm, iid, "score", slot)

        def replica(slot):
            with ThreadPoolExecutor(ready_slots[slot]) as lanes:
                for f in [lanes.submit(lane, slot) for _ in range(ready_slots[slot])]:
                    f.result()
            (WORK / f"idle-{slot}").touch()

        with ThreadPoolExecutor(len(ready_slots)) as pool:
            list(pool.map(replica, ready_slots))
    results = []
    for iid in TASKS:
        for arm in ARMS:
            terminal = WORK / "generation" / arm / iid / "terminal.json"
            score = WORK / "scores" / arm / iid / "score.json"
            t = read(terminal) if terminal.exists() else {}
            grade = read(score) if score.exists() else {}
            resolved = grade.get("resolved")
            results.append(
                dict(
                    task=iid,
                    arm=arm,
                    terminal=t,
                    score=grade,
                    correct_finish=bool(t.get("finished") and resolved)
                    if isinstance(resolved, bool)
                    else None,
                )
            )
    write(WORK / "summary.json", results)
    if any(r["correct_finish"] is None for r in results):
        raise RuntimeError("Inspect unresolved branches")


if __name__ == "__main__":
    os.umask(0o077)
    op, *args = sys.argv[1:]
    if op == "freeze":
        freeze()
    else:
        plan = read(PLAN)
        assert all(digest(ROOT / p) == sha for p, sha in plan["source"].items())
        if op == "queue":
            queue(json.loads(args[0]))
        elif op in ("generate", "score") and args[0] in ARMS and args[1] in TASKS:
            if op == "generate":
                worker(*args, plan)
            else:
                grade(*args[:2])
        else:
            raise ValueError(op)
