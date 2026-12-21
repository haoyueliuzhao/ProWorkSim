"""Offline inference. Exercise the interrupted SDK operations inside disposable actors."""
# ruff: noqa: E402 -- resolve local runtime before loading SDK controls.

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import json
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.extend([str(ROOT / "src"), str(ROOT / "tools")])
from proworksim_coding.actor import Actor
from proworksim_coding.continuation import worker_turn
from proworksim_coding.flow_runtime import restore
from check_v339 import answer, DEFAULT_MODEL

PARENT = ROOT / "runs/local-v353r1"
ART = ROOT / "artifacts/local-v353r2"
CASES = [
    ("sphinx-doc__sphinx-9320", "G01-320", "C", "chatcmpl-935a73e0910ed3e5"),
    ("django__django-14155", "G01-321", "A", "chatcmpl-b3743a741188d90f"),
]


class Probe(Actor):
    def send(self, msg):
        if isinstance(msg, dict) and "member" in msg and "head" in msg:
            msg = dict(msg, script_timeout=3)
        super().send(msg)

    def read(self, timeout):
        return super().read(min(timeout, 75))


def run(case):
    iid, key, m, request = case
    seed = key.split("-")[1]
    point = json.loads((PARENT / "opening" / seed / iid / "boundary.json").read_bytes())
    t, states, _ = restore(point)
    t.task["factor"] = "G01"
    calls = PARENT / "generation" / key / iid / "calls" / m
    (raw,) = [
        d
        for p in calls.glob("*/response.json")
        if (d := json.loads(p.read_bytes()))["id"] == request
    ]
    (fn,) = raw["choices"][0]["message"]["tool_calls"]
    assert fn["function"]["name"] == "terminal"
    args = json.loads(fn["function"]["arguments"])
    with TemporaryDirectory() as folder:
        a = Probe(t.task, m, True, Path(folder), DEFAULT_MODEL)
        try:
            a.send(dict(restore=states[m]))
            assert a.read(120)["restored"] == t.task["base_tree"]

            def turn(command):
                return worker_turn(
                    a,
                    t,
                    m,
                    [],
                    lambda *_: answer("terminal", dict(command=command)),
                    None,
                    dict(phase="independent", remaining_team_tokens=point["remaining"]),
                )

            first = turn(args["command"])
            follow = turn("printf 'actor-still-responsive\\n'")
            rc = first["actions"][0]["exit_code"]
            alive = follow["actions"][0]["exit_code"] == 0 and "actor-still-responsive" in str(
                follow["initial_observation"]
            )
            print(
                iid,
                rc,
                alive,
                first["script_commands"],
                str(first["initial_observation"])[-300:],
                flush=True,
            )
            assert alive and rc == (124 if seed == "320" else 0)
            return dict(
                task=iid,
                arm=key,
                member=m,
                request=request,
                command_digest=hashlib.sha256(args["command"].encode()).hexdigest(),
                test_deadline=3,
                observed_exit=rc,
                next_command_passed=alive,
            )
        finally:
            a.close()


if __name__ == "__main__":
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(run, CASES))
    ART.mkdir(exist_ok=True)
    (ART / "controls.json").write_text(
        json.dumps(dict(results=results, model_calls=0), indent=2) + "\n"
    )
