"""One fresh public Xarray issue, four native arms, isolated post-hoc official grading."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE.parent), str(ROOT / "src")]
from launch_native_trial import WORK, LABEL, ART, host
from proworksim_coding.actor import public_task
from proworksim_coding.model import Local, DEFAULT_MODEL

TASK = "pydata__xarray-4687"
PANEL = ROOT / "artifacts/local-v335/protocol.json"
PLAN = ART / "protocol.json"
ARMS = "DIKS"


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
    task = public_task(PANEL, TASK)
    controls = [r for r in read(PANEL.with_name("controls.json")) if r["task"] == TASK]
    assert {r["control"]: r["result"]["resolved"] for r in controls} == dict(gold=True, empty=False)
    ART.mkdir(exist_ok=True)
    files = [
        *sorted((ROOT / "src/proworksim_coding").glob("*.py")),
        HERE,
        HERE.with_name("launch_native_trial.py"),
        PANEL,
        HERE.with_name("score_verified25.py"),
        HERE.with_name("prepare_v335.py"),
    ]
    write(
        PLAN,
        dict(
            task=TASK,
            base=task["base_tree"],
            head=task["actor_head"],
            actor=task["actor_image"],
            public_sha256=hashlib.sha256(task["issue"].encode()).hexdigest(),
            arms=list(ARMS),
            model=DEFAULT_MODEL,
            revision=read(PANEL)["revision"],
            seed=318,
            team_limit=5000000,
            context=131072,
            thinking=True,
            worker_output=32768,
            organization_output=4096,
            attempts_per_arm=1,
            controls={x["control"]: x["result"]["resolved"] for x in controls},
            independent_openings=True,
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


def grade(arm):
    from prepare_v335 import install_scorer

    sc = install_scorer()
    sc.score(TASK, arm, LABEL, LABEL, frozen_panel=PANEL)


def worker(arm, slot, plan):
    from proworksim_coding.team import run

    dst = WORK / "generation" / arm / TASK
    task = public_task(PANEL, TASK)
    assert hashlib.sha256(task["issue"].encode()).hexdigest() == plan["public_sha256"]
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
    slots = sorted(slots, key=lambda x: -slots[x])
    ready_slots = []
    for i in slots:
        try:
            ready(i)
            ready_slots.append(i)
        except Exception:
            traceback.print_exc()
    if not ready_slots:
        raise RuntimeError("No compatible socket")
    log = WORK / "progress.jsonl"

    def event(arm, phase, **kw):
        obj = dict(time=time.time(), arm=arm, phase=phase, **kw)
        with log.open("a") as out:
            print(json.dumps(obj), file=out)
        print(obj, flush=True)

    def do(arm, phase, slot):
        launch = host.LAUNCH if phase == "score" else ["/usr/bin/python3"]
        event(arm, phase, slot=slot)
        with (WORK / f"{arm}-{phase}.log").open("xb") as out:
            rc = subprocess.run(
                [*launch, str(HERE), phase, arm, str(slot)], cwd=ROOT, stdout=out, stderr=out
            ).returncode
        event(arm, phase + "_end", return_code=rc)
        return rc

    with ThreadPoolExecutor(2) as scoring:

        def one(index):
            arm = ARMS[index]
            slot = ready_slots[index % len(ready_slots)]
            if (WORK / "PAUSE").exists():
                return
            if do(arm, "generate", slot) == 0:
                return scoring.submit(do, arm, "score", slot)

        # Keep a whole arm on one replica. vLLM queues excess members.
        with ThreadPoolExecutor(min(4, 2 * len(ready_slots))) as pool:
            for job in [pool.submit(one, i) for i in range(len(ARMS))]:
                try:
                    job.result()
                except Exception:
                    traceback.print_exc()
    result = {}
    for arm in ARMS:
        path = WORK / "generation" / arm / TASK / "terminal.json"
        score = WORK / "scores" / arm / TASK / "score.json"
        result[arm] = dict(
            terminal=read(path) if path.exists() else None,
            score=read(score) if score.exists() else None,
        )
    write(WORK / "summary.json", result)
    if not all(r["score"] and isinstance(r["score"]["resolved"], bool) for r in result.values()):
        raise RuntimeError("Inspect unresolved arms")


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
        elif op in ("generate", "score") and args[0] in list(ARMS):
            if op == "generate":
                worker(*args, plan)
            else:
                grade(args[0])
        else:
            raise ValueError(op)
