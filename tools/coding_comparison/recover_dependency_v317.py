"""First paid prefix after a pre-model startup failure, in a separate process and directory."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_windows_v317 as r
import run_managed_coding as managed
from proworksim.software_benchmark_runtime_inputs_v203_2_3_r3 import public_dependency_descriptor
from proworksim.software_benchmark_candidates_v054 import checked
from proworksim.storage import json_bytes
from initial_budget_v266 import usage
from run_windows_v317 import old, GEN, DEST, PLAN, ARMS
from proworksim import software_benchmark_public_dependencies_v130 as deps

I = deps.TASK
NEW = "prefix-dependency-r1"
ORIGINAL = GEN / r.PREFIX / I
RECORD = DEST / "dependency-repair.json"


def proposal():
    original = old.read(ORIGINAL / "generation-status.json")
    if (
        original["status"] != "technical_unknown"
        or original["actual_usage"]
        or usage(I, r.V + "-prefix", path=r.CASH)
    ):
        raise ValueError("Not a zero-call startup")
    if not old.read(ORIGINAL / "episode/actor/cleanup.json")["owned_actor_removed"]:
        raise ValueError("Actor still exists")
    if (
        "needs its frozen public pytest-httpbin dependency profile"
        not in (ORIGINAL / "episode/actor/actor.stderr").read_text()
    ):
        raise ValueError("Other failure")
    return dict(
        task=I,
        original=old.digest(ORIGINAL / "generation-status.json"),
        profile=public_dependency_descriptor(I),
        revision=NEW,
        script=old.digest(Path(__file__)),
        protocol=old.digest(PLAN),
        cap=r.CAP,
        reason="Bind the existing offline public dependency profile at contract and upload time. No change to task, solver policy, budget or scorer.",
    )


def bind_actor():
    descriptor = public_dependency_descriptor(I)
    manifest = old.read(checked(descriptor["manifest"]))
    root = descriptor["actor_root"]
    dest = root + "/site/"
    files = {root + "/manifest.json": (checked(descriptor["manifest"]).read_bytes(), 0o444)}
    for name, meta in manifest["files"].items():
        path = deps.OUTPUT / "site" / name
        if not path.resolve().is_relative_to((deps.OUTPUT / "site").resolve()):
            raise ValueError(name)
        files[dest + name] = (checked(dict(path=str(path), **meta)).read_bytes(), 0o444)
    original = managed.Actor.start
    g = original.__globals__

    def contract(cfg):
        if cfg["instance_id"] != I or cfg["public_test_dependencies"] is not None:
            raise ValueError("Dependency override outside the registered task")
        cfg["public_test_dependencies"] = descriptor
        return g["contract_for_actor"](cfg)

    def upload(container, payload):
        return g["upload"](
            container,
            {
                **payload,
                **files,
                "/pws/control/public-test-dependencies.json": (json_bytes(descriptor), 0o444),
            },
        )

    return old.bind(original, contract_for_actor=contract, upload=upload)


def worker(arm, plan):
    base = SimpleNamespace(
        **{
            **vars(r.prev),
            "run": old.bind(r.prev.run, PREFIX=NEW),
            "observer": old.bind(r.prev.observer, PREFIX=NEW),
        }
    )

    def view(strategy, spec, condition):
        return r.team.workflow(strategy, spec, r.PREFIX if condition == NEW else condition)

    team = SimpleNamespace(**{**vars(r.team), "workflow": view})
    with patch.object(managed.Actor, "start", bind_actor()):
        old.bind(r.run, PREFIX=NEW, prev=base, team=team)(I, arm, plan)


def start():
    if any((GEN / a / I / "started.json").exists() for a in [NEW, *ARMS]):
        raise ValueError("Existing recovery or branches")
    paid, held = r.ledger()
    if not r.capacity() or paid + held + r.ESTIMATE > r.CAP:
        raise ValueError("Insufficient resources")
    old.freeze_file(RECORD, proposal())
    dispatch = old.bind(r.dispatch, __file__=__file__)
    state = dict(prefix=dispatch(I, NEW), arms={})
    report = GEN / "dependency-repair.json"
    old.save(report, state)
    if state["prefix"] != "captured":
        return

    def launch(arm):
        result = dispatch(I, arm)
        return dict(generated=result, score=r.grade(I, arm) if result == "closed" else None)

    with ThreadPoolExecutor(4) as pool:
        futures = {a: pool.submit(launch, a) for a in ARMS}
        for a, f in futures.items():
            state["arms"][a] = repr(f.exception()) if f.exception() else f.result()
            old.save(report, state)


if __name__ == "__main__":
    cmd, *args = sys.argv[1:]
    plan = old.read(PLAN)
    if r.protocol() != plan:
        raise ValueError("Protocol drift")
    if cmd == "start":
        start()
    elif cmd == "worker" and args[0] == I and args[1] in (NEW, *ARMS):
        if old.read(RECORD) != proposal():
            raise ValueError("Recovery drift")
        worker(args[1], plan)
    else:
        raise ValueError("Invalid request")
