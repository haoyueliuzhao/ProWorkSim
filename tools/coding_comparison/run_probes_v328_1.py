"""One paired local decision per frozen request. Never run a model-proposed action."""

import fcntl
import json
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from threading import Lock

from replay_local_v328_1 import WORK, ART, read, local, digest
import peer_trial_v326 as profiles
import queue_local_v326 as pool

VERSION = "v328r1"
OUTPUT = WORK / "responses"
LOCK = Lock()


def log(stage, **kw):
    with LOCK, (WORK / "events.jsonl").open("a") as out:
        print(json.dumps(dict(stage=stage, time=time.time(), **kw)), file=out)


def evaluate(pair, tag, replica):
    from copy import copy
    from types import FunctionType
    import jsonschema

    name = pair["label"]
    dest = OUTPUT / name / tag
    dest.mkdir(parents=True, exist_ok=False)
    try:
        payload = read(WORK / "requests" / name / (tag + ".json"))
        t = time.time()
        # Use a separate socket suffix in each callable, never mutate a global across threads.
        post = FunctionType(
            local.request.__code__,
            dict(vars(local), REPLICA=replica),
            argdefs=local.request.__defaults__,
        )
        response = post("Q", "/v1/chat/completions", payload)
        local.dump(dest / "response.json", response)
        choice = response["choices"][0]
        msg = choice["message"]
        calls = msg.get("tool_calls") or []
        action = None
        valid = False
        args = {}
        if len(calls) == 1:
            fn = calls[0]["function"]
            action = fn["name"]
            available = {
                z["function"]["name"]: z["function"]["parameters"] for z in payload["tools"]
            }
            try:
                args = json.loads(fn["arguments"])
                if action in available and choice["finish_reason"] == "tool_calls":
                    jsonschema.Draft7Validator(available[action]).validate(args)
                    valid = True
            except (ValueError, TypeError, jsonschema.ValidationError):
                pass
        result = dict(
            label=name,
            condition=tag,
            replica=replica,
            model=response["model"],
            usage=local.normalized(response),
            stop=choice["finish_reason"],
            calls=len(calls),
            valid=valid,
            action=action,
            proposal=copy(args) if valid and pair["member"] == "osa" else None,
            seconds=round(time.time() - t, 2),
        )
        assert response["model"] == local.model("Q")
    except Exception as exc:
        result = dict(label=name, condition=tag, error=repr(exc)[:220])
    local.dump(dest / "record.json", result)
    log("response", **result)
    return result


def main():
    os.umask(0o077)
    local.WORK = pool.WORK = WORK
    local.VERSION = "local-" + VERSION
    assert os.getuid() != 0 and read(ART / "sdk-Q.json")["submission_checked"]
    plan = read(ART / "plan.json")
    for path in [
        Path(__file__),
        Path(__file__).with_name("replay_local_v328_1.py"),
        local.ROOT / "src/proworksim/software_team_v328_1.py",
    ]:
        assert digest(path) == plan["sources"][path.name]
    for pair in plan["metadata"]:
        for tag, h in pair["requests"].items():
            assert digest(WORK / "requests" / pair["label"] / (tag + ".json")) == h
    fraction = profiles.FRACTIONS[VERSION]
    pool.QWEN_FRACTION = fraction
    cards = pool.sample(True)[:3]
    while cards and not pool.host_ok(len(cards)):
        cards.pop()
    if not cards:
        raise SystemExit("No eligible capacity")
    services = {}
    try:
        for i, card in enumerate(cards):
            if card not in pool.sample(True):
                break
            unit = f"proworksim-{VERSION}-q{i}.service"
            services[unit] = pool.unit_start(
                unit,
                [
                    *pool.LAUNCH,
                    str(pool.CODE / "serve_local_v318.py"),
                    "Q",
                    str(card),
                    VERSION,
                    str(i),
                    "shared",
                ],
                600,
                48,
                5400,
            )
        logs = [WORK / f"runtime-Q-{i}/service.log" for i in range(len(services))]
        if not logs:
            raise RuntimeError("Capacity changed")
        log("loading", cards=cards[: len(logs)])
        for _ in range(210):
            if any(pool.invocation(u) != v for u, v in services.items()):
                raise RuntimeError("Replica exited")
            if all(
                log_file.exists()
                and "Application startup complete" in log_file.read_text(errors="replace")
                for log_file in logs
            ):
                break
            time.sleep(4)
        else:
            raise TimeoutError("warmup")
        lanes = profiles.concurrency(
            [profiles.cache_capacity(log_file.read_text(errors="replace")) for log_file in logs]
        )
        for i in range(len(logs)):
            local.REPLICA = i
            (model,) = local.request("Q", "/v1/models")["data"]
            assert model["id"] == local.model("Q") and model["max_model_len"] == 131072
        OUTPUT.mkdir(exist_ok=False)
        log("active", lanes=lanes)
        jobs = []
        with ExitStack() as stack:
            queues = [stack.enter_context(ThreadPoolExecutor(n)) for n in lanes]
            for i, pair in enumerate(plan["metadata"]):
                replica = i % len(queues)
                for tag in ("old", "new") if i % 2 == 0 else ("new", "old"):
                    jobs.append(queues[replica].submit(evaluate, pair, tag, replica))
            results = [f.result() for f in jobs]
        local.dump(OUTPUT / "summary.json", results)
        log("complete", requests=len(results))
    finally:
        for unit, uid in services.items():
            if pool.invocation(unit) == uid:
                subprocess.run(["systemctl", "--user", "stop", unit], check=False)
        log("released")


if __name__ == "__main__":
    with (WORK / "coordinator.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if OUTPUT.exists():
            raise SystemExit("Existing run")
        main()
