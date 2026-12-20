"""Isolated diagnostic only. No outputs are sent to either model branch."""

import json
import os
import re
import sys
import shlex
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(Path(__file__).resolve().parent), str(ROOT / "tools"), str(ROOT / "src")]
from check_v339 import answer, DEFAULT_MODEL
from points_v341 import old, point
from proworksim_coding.actor import Actor
from proworksim_coding.continuation import worker_turn
from native_v339 import read, write
from control_v341r2 import ART


def check():
    t, _ = point("B8")
    state = read(old.SAVE / "B8/B.json")["state"]
    patch = state["inbox"] + "/" + next(iter(state["files"]))
    row = next(r for r in read(old.PANEL)["rows"] if r["instance_id"] == t.task["instance_id"])
    cfg = read(Path(row["configuration"]["path"]))["public_test_entry"]
    assert cfg["admitted"] and cfg["source"] == "public_repository"
    command = shlex.join(cfg["argv"] + ["admin_filters"])
    info = dict(public_command=command, model_calls=0)
    with TemporaryDirectory() as folder:
        actor = Actor(t.task, "B", True, Path(folder), DEFAULT_MODEL)
        try:
            old.restore(actor, state)

            def run(cmd):
                def callback(member, wire):
                    assert wire.get("tools")
                    return answer("terminal", dict(command=cmd, timeout=120))

                r = worker_turn(actor, t, "B", [], callback, None)
                t.step(dict(r, member="B"))
                return r

            for label in ["base", "candidate"]:
                if label == "candidate":
                    r = run("git apply " + patch)
                    assert r["after"] == t.current["A"]
                r = run(command)
                assert r["before"] == r["after"]
                actor.send({"save_point": True})
                events = actor.read(120)["state"]["events"]
                obs = [
                    e["observation"]
                    for e in events
                    if e.get("tool_name") == "terminal" and e.get("observation")
                ][-1]
                text = json.dumps(obs, ensure_ascii=False)
                info[label] = dict(
                    tree=r["after"],
                    exit_code=r["actions"][0]["exit_code"],
                    tests=re.findall(r"Ran (\d+) tests?", text),
                    errors=re.findall(r"FAILED \(([^)]*)\)", text),
                    uninitialized_ordering="local variable 'ordering' referenced before assignment"
                    in text,
                )
                print(label, info[label], flush=True)
        finally:
            actor.close()
    return info


if __name__ == "__main__":
    os.umask(0o077)
    write(ART / "public-diagnostic.json", check())
