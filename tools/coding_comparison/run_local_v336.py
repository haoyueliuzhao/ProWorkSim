"""Bounded, paired single-decision experiment. No worker or scorer invocation."""

import json
import sys
import os
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from copy import deepcopy
from hashlib import sha256
import traceback

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_local_v335 import ROOT, WORK as PARENT, read, digest, verify
from pilot_gpu_v336 import invoke

HERE = Path(__file__).resolve()
ART = ROOT / "artifacts/local-v336"
WORK = PARENT.with_name("local-v336")
PROTOCOL = ART / "protocol.json"
# One state per task. Independent statements must actually exist.
SITES = [
    ("11206", 100),
    ("23299", 53),
    ("4687", 20),
    ("14894", 14),
    ("23314", 98),
    ("13798", 70),
    ("7462", 22),
    ("25931", 38),
]
ROLES = ["organization", "implementation", "diagnosis", "verification", "integration", "system"]


def hash_json(x):
    return sha256(json.dumps(x, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def archive(path, obj):
    path.parent.mkdir(exist_ok=True, parents=True)
    with path.open("x") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)
        f.write("\n")


def inputs(site):
    from proworksim import software_evidence_choice_v336 as policy

    ep = PARENT / "generation/Q-D" / site["task"] / "episode"
    original = read(ep / "osa-api" / site["request"] / "http_request.raw")
    body = json.loads(original["messages"][-1]["content"])
    resume = read(ep / "natural-boundaries" / str(site["step"]) / "resume-state.json")
    assert body["decision_state"]["project_state"]["event"]["step"] == site["step"]
    assert all(
        v["operations"] == resume["candidates"][k]["operations"] for k, v in body["choices"].items()
    )
    assert set(body["choices"]) <= set(resume["candidates"])
    body["decision_state"]["resource_state"].update(resume["resources"])
    both = [policy.packet(body, arm) for arm in [False, True]]
    assert both[1]["independent_evidence"] and both[0] == dict(both[1], independent_evidence={})
    opts = policy.fields(both[0], original["tools"][0]["function"]["parameters"])
    assert set(both[1]["independent_evidence"]) <= set(opts["basis"])
    return both, opts


def prepare():
    from proworksim import software_evidence_choice_v336 as policy

    plan = verify()
    sites = []
    for suffix, step in SITES:
        (task,) = [t for t in plan["primary"] if t.endswith("-" + suffix)]
        ep = PARENT / "generation/Q-D" / task / "episode"
        (marker,) = [
            read(f) for f in (ep / "natural-boundaries").glob("*.json") if read(f)["step"] == step
        ]
        d = ep / "natural-boundaries" / str(step)
        proof = read(d / "checkpoint/manifest.json")
        assert (
            proof["identity"] == marker["checkpoint"] and proof["prefix_tokens"] == marker["prefix"]
        )
        assert digest(d / "checkpoint/state.json") == proof["files"]["state.json"]
        assert (
            marker["remaining"] == 5_000_000 - marker["prefix"] - marker["opening"] - marker["osa"]
        )
        for call in read(ep.parent / "local-calls.json"):
            if call["role"] != "osa":
                continue
            f = ep / "osa-api" / call["request"] / "http_request.raw"
            original = read(f)
            body = json.loads(original["messages"][-1]["content"])
            if body["decision_state"]["project_state"]["event"]["step"] == step:
                break
        else:
            raise ValueError("Missing original public request")
        # Exclude historical action and response including any repair attempt.
        assert not body.get("repair")
        site = dict(
            task=task,
            step=step,
            request=call["request"],
            raw=digest(f),
            state=digest(d / "resume-state.json"),
            **{k: marker[k] for k in ("checkpoint", "prefix", "opening", "osa", "remaining")},
        )
        both, opts = inputs(site)
        site.update(
            menu=len(both[0]["choices"]),
            evidence=len(both[1]["independent_evidence"]),
            hashes=[hash_json(policy.wire(data, opts)) for data in both],
        )
        sites.append(site)
    files = [
        HERE,
        Path(policy.__file__),
        HERE.with_name("pilot_gpu_v336.py"),
        ART / "design.md",
        ROOT / "src/proworksim/software_team_v335r1.py",
    ]
    frozen = dict(
        sites=sites,
        arms=["R0", "R1"],
        seed=336,
        model=plan["model"],
        revision=plan["revision"],
        max_calls_per_arm=2,
        thinking=True,
        context=131072,
        main_output=4096,
        field_repair_output=768,
        sources={str(f.relative_to(ROOT)): digest(f) for f in files},
    )
    archive(PROTOCOL, frozen)
    print([(s["task"], s["step"], s["menu"], s["evidence"]) for s in sites])


def dispatch(site, arm, slot):
    import local_inference_v318 as local
    import local_tools_v320 as tools
    from proworksim import software_evidence_choice_v336 as policy

    tools.install(local, slot, max_replicas=4)
    local.VERSION = "local-v330r2"
    local.WORK = WORK
    local.SEED = 336
    local.ROUTES = {arm: ("Q", "Q")}
    local.configure("Q")
    data, options = inputs(site)
    x = 0 if arm == "R0" else 1
    data = data[x]
    assert hash_json(policy.wire(data, options)) == site["hashes"][x]
    root = WORK / arm / site["task"]
    root.mkdir(parents=True, exist_ok=False)
    meter = local.Meter(dict(instance_id=site["task"]), arm, site["remaining"], root)
    audit = dict(
        task=site["task"], step=site["step"], arm=arm, slot=slot, status="INVALID", correction=[]
    )
    prior = errors = None
    try:
        for n in range(2):
            if (WORK / "PAUSE").exists():
                raise RuntimeError("paused")
            w = policy.wire(data, options, prior, errors)
            estimate = local.estimate("Q", w) + 64
            if estimate > local.INPUT:
                raise RuntimeError("input limit")
            answer = meter.call(w, "osa", "osa", root / "api", estimate)
            try:
                prior, errors = policy.parse(answer, data, options, prior, errors)
            except (ValueError, TypeError, KeyError, AttributeError, IndexError) as exc:
                audit.update(error=str(exc)[:185])
                break
            if not errors:
                audit.update(policy.resolve(data, prior))
                break
            audit["correction"].append(dict(locked=prior, invalid=errors))
    except Exception as e:
        audit.update(status="technical_unknown", error=repr(e)[:360])
        traceback.print_exc()
    audit.update(
        tokens=meter.tokens,
        calls=len(meter.calls),
        seconds=sum(c["seconds"] for c in meter.calls),
        output=sum(c["output_tokens"] for c in meter.calls),
        thinking=sum(c["reasoning_tokens"] or 0 for c in meter.calls),
    )
    archive(root / "decision.json", audit)
    print(site["task"], arm, audit["status"], meter.tokens, flush=True)


def queue(plan, slots):
    # A matched pair uses the same physical replica and seed. Alternate dispatch order.
    lane = [int(k) for k, v in slots.items() for _ in range(v // 2)]
    if not lane:
        raise RuntimeError("Insufficient matched lanes")

    def pair(j):
        site = plan["sites"][j]
        slot = lane[j % len(lane)]
        arms = plan["arms"][:: (-1 if j % 2 else 1)]

        def one(arm):
            with_log = WORK / f"{j}-{arm}.log"
            rc = invoke("v336", ["decision", j, arm, slot], with_log)
            return [j, arm, rc]

        with ThreadPoolExecutor(2) as pool:
            return list(pool.map(one, arms))

    def loop(i):
        for j in range(i, len(plan["sites"]), len(lane)):
            if (WORK / "PAUSE").exists():
                break
            print(pair(j), flush=True)

    with ThreadPoolExecutor(len(lane)) as pool:
        for f in as_completed([pool.submit(loop, i) for i in range(len(lane))]):
            f.result()
    results = [read(d) for d in sorted(WORK.glob("R?/*/decision.json"))]
    archive(WORK / "results.json", results)
    assert len(results) == 16


if __name__ == "__main__":
    os.umask(0o077)
    cmd, *args = sys.argv[1:]
    if cmd == "freeze":
        prepare()
    else:
        plan = read(PROTOCOL)
        assert all(digest(ROOT / p) == v for p, v in plan["sources"].items())
        if cmd == "queue":
            queue(plan, json.loads(args[0]))
        elif cmd == "decision":
            assert args[1] in plan["arms"]
            dispatch(plan["sites"][int(args[0])], args[1], int(args[2]))
        else:
            raise ValueError(cmd)
