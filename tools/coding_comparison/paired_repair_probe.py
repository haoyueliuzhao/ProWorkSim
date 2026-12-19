"""Paired one-turn local probe. No grades, later decisions or other workers' private messages."""
# ruff: noqa: E402 -- private Python starts with -I, so bootstrap the project imports.

from concurrent.futures import ThreadPoolExecutor, as_completed
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(Path(__file__).resolve().parent), str(ROOT / "src")]
import local_inference_v318 as local
from slot_repair_replay import WORK, LOG, profile
from audit_versions_v333 import identity
from replay_repair_order import CASES, GEN, load
from proworksim import software_repair_order as orders, software_repair_tools as tools
from proworksim.software_context_builder_v230 import compact

OUT = ROOT / "artifacts/local-v333r5-replay"
SEEDS = (318, 319, 320)
PLAN = dict(
    cases=CASES,
    seeds=SEEDS,
    phases=["before", "retry"],
    arms=["r6", "r7"],
    endpoint={
        "57": "current read_file xarray/core/rolling.py",
        "88": "read_file or search_file xarray/core/rolling.py",
        "54": "create_file new relative Python reproduction, parsable",
        "72": "sympy subset test_bug_repro.py",
    },
    retry="Forced same rejected action and original feedback on frozen state; add r7 recovery projection only for r7",
    unit="one autonomous tool choice, static admission only, no automatic rerun",
)


def prefix(ep, n):
    slots = {}
    choices = {}
    events = {}
    with (ep / "runtime/experience.jsonl").open() as f:
        for line in f:
            e = json.loads(line)
            p = e["payload"]
            if e["kind"] == "organization_work_opportunity_v049":
                slots[p["opportunity_id"]] = p["opportunity_ordinal"]
            elif e["kind"] == "policy_decision":
                d = p["decision"]
                choices[d.get("model_call_id")] = d
            elif e["kind"] == "model_action_link":
                step = slots[p["opportunity_id"]]
                events[step] = (
                    e["worker_id"],
                    choices[p["model_call_id"]],
                    p.get("world_response") or {},
                )
                if step == n:
                    return events
    raise ValueError("missing action")


def restore(ep, n, ctx):
    events = prefix(ep, n)
    actor, decision, reply = events.pop(n)
    tree = load(ep / "actor/initial-tree.json")
    files = tree["files"]
    meta = tree["entry_metadata"]
    ref = ctx["workspace"]["version"]
    tests = {}
    reads = []
    v = "v1"
    for member, dec, r in events.values():
        if not r.get("ok"):
            continue
        result = r.get("result") or {}
        t = result.get("versioned_test")
        if t:
            tests[str(t["test_sequence"])] = t
        if actor != member:
            continue
        act = dec["action"]
        if act in orders.EDITS:
            a = dec["arguments"]
            assert act == "create_file" and a["path"] not in files
            files[a["path"]] = a["text"]
            meta[a["path"]] = dict(kind="file", encoding="utf-8", mode="100644")
            assert (
                identity(files) == result["files_sha256"]
                and identity(meta) == result["entry_metadata_sha256"]
            )
            v = result["source_reference"]["version_id"]
        if act == "read_file" and result.get("source_reference") == ref:
            reads.append(result["path"])
    assert v == ref["version_id"] and reply["ok"] is False
    (op,) = [
        o
        for o in load(ep / "decisions" / f"{n - 1:04d}" / "decision.json")["completed"]
        if o.get("role") == "repair_candidate"
    ]
    assert op["member"] == actor and op["version"] == v
    world = SimpleNamespace(audit_state=lambda: {"tests": tests}, available_workers=lambda: [actor])
    with patch.object(orders.repair, "repair_state", return_value=ctx["repair_status"]):
        order = orders.assign(world, SimpleNamespace(stopped=[], work_ended=[]), op)
    return tree, world, order, list(dict.fromkeys(reversed(reads)))[:5], decision, reply


def prepare(iid, n, key):
    ep = next(GEN.glob("*-" + iid)) / "episode"
    p = ep / "api" / key
    original = load(p / "http_request.raw")
    call = load(p / "http_response.raw")["choices"][0]["message"]["tool_calls"][0]
    ctx = json.loads(original["messages"][-1]["content"])["decision_context"]
    tree, world, order, recent, dec, err = restore(ep, n, ctx)
    assert (
        call["function"]["name"] == dec["action"]
        and json.loads(call["function"]["arguments"]) == dec["arguments"]
    )
    assert original["chat_template_kwargs"]["enable_thinking"] and original["seed"] == 318
    requests = {}
    for phase in PLAN["phases"]:
        for arm in PLAN["arms"]:
            w = deepcopy(original)
            msgs = w["messages"]
            body = json.loads(msgs[-1]["content"])
            dc = body["decision_context"]
            reply = deepcopy(err)
            if arm == "r7":
                for tool in w["tools"]:
                    tools.constrain(tool["function"], dc["public_tests"]["frontend"])
                tools.scrub(msgs[:-1], dc["workspace"]["version"])
                if recent:
                    dc["recent_existing_paths"] = recent
                assigned = deepcopy(order)
                if phase == "retry":
                    rejection = reply["error"]["rejection"]
                    if rejection["code"] == "source_path_not_found":
                        rejection["context"]["existing_paths"] = tools.suggestions(
                            dec["arguments"]["path"], tree["files"], recent
                        )
                    orders.advance(assigned, world, dict(decision=dec, response=reply))
                dc["repair_order"] = orders.display(world, assigned)
                dc["priority_work"] = (
                    "Use the bound evidence and expected product in repair_order. Choose the technical method. A rejected action made no change."
                )
                msgs[-1]["content"] = compact(body)
            if phase == "retry":
                msgs.extend(
                    [
                        dict(
                            role="assistant",
                            content=None,
                            tool_calls=[{k: call[k] for k in ("id", "type", "function")}],
                        ),
                        dict(
                            role="tool",
                            name=dec["action"],
                            tool_call_id=call["id"],
                            content=compact(reply),
                        ),
                        deepcopy(msgs[-1]),
                    ]
                )
            requests[phase, arm] = w
    assert requests["before", "r6"] == original
    return tree, requests


def send(name, w):
    d = WORK / "calls" / name
    d.mkdir(parents=True, exist_ok=True)
    if (d / "response.json").exists():
        assert load(d / "request.json") == w
        return
    with (d / "request.json").open("x") as f:
        json.dump(w, f, ensure_ascii=False)
    start = time.time()
    res = local.request("Q", "/v1/chat/completions", w)
    with (d / "response.json").open("x") as f:
        json.dump(res, f, ensure_ascii=False)
    (d / "seconds").write_text(str(time.time() - start))
    print(name, res["usage"]["total_tokens"], res["choices"][0]["finish_reason"], flush=True)


def jobs():
    snapshots = {n: prepare(i, n, k)[1] for i, n, k in CASES}
    for phase in PLAN["phases"]:
        for j, seed in enumerate(SEEDS):
            for i, (iid, n, _) in enumerate(CASES):
                for arm in PLAN["arms"][:: (-1 if (i + j) % 2 else 1)]:
                    yield (
                        f"{iid}-{n}-{phase}-{seed}-{arm}",
                        dict(snapshots[n][phase, arm], seed=seed),
                    )


def main():
    os.umask(0o077)
    tasks = dict(jobs())
    plan = dict(PLAN, inputs={k: sha256(compact(w).encode()).hexdigest() for k, w in tasks.items()})
    dest = OUT / "plan.json"
    if sys.argv[1:] == ["freeze"]:
        OUT.mkdir(exist_ok=True)
        with dest.open("x") as f:
            json.dump(plan, f, indent=2)
        print("Frozen", len(tasks))
        return
    assert sys.argv[1:] == ["run"] and load(dest) == json.loads(json.dumps(plan))
    local.WORK = WORK
    local.VERSION = "local-v333r5"
    local.REPLICA = 0
    lanes = profile.concurrency([profile.cache_capacity(LOG.read_text(errors="replace"))])[0]
    model = local.request("Q", "/v1/models")["data"][0]
    assert model["id"] == next(iter(tasks.values()))["model"] and model["max_model_len"] == 131072
    print("lanes", lanes, flush=True)
    failures = []
    with ThreadPoolExecutor(lanes) as pool:
        pending = {pool.submit(send, k, w): k for k, w in tasks.items()}
        for f in as_completed(pending):
            if f.exception():
                failures.append(pending[f])
                print(pending[f], str(f.exception())[:160], flush=True)
    if failures:
        raise RuntimeError(failures)


if __name__ == "__main__":
    main()
