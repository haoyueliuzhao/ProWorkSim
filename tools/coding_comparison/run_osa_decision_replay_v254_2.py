"""Paired decision-only diagnostic on immutable, pre-outcome public snapshots."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_osa_coverage_pair as queue
from proworksim import software_osa_evidence_v253 as base
from proworksim import software_osa_evidence_v254_1 as revised
from proworksim import software_osa_plan_v254_2 as always
from proworksim.software_organization_intent_v248_6 import compile_intent
from proworksim.software_benchmark_deepseek_api_v055 import load_api_key
from proworksim.software_benchmark_deepseek_api_v203_2_3 import DirectHTTPS

FOLLOWUP = "--required-plan" in sys.argv
V = "osa-decision-v254-2-required" if FOLLOWUP else "osa-decision-v254-2"
ROOT = queue.ROOT
ART = ROOT / "artifacts" / V
OUT = queue.RUN / "generation" / V
read = lambda p: json.loads(p.read_bytes())
cap = read(ROOT / "artifacts/osa-evidence-v254/protocol.json")["cap_nanoyuan"]


def save(p, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def digest(obj):
    return sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def freeze():
    ART.mkdir(parents=True, exist_ok=True)
    if FOLLOWUP:
        original = read(ROOT / "artifacts/osa-decision-v254-2/protocol.json")
        manifest = {}
        for task, case in original["cases"].items():
            prior = read(queue.RUN / "generation/osa-decision-v254-2" / task / "revised/input.json")
            assert digest(prior) == case["arms"]["revised"]["hash"]
            state = prior["state"]
            w = always.wire(state)
            obj = dict(state=state, wire=w)
            assert json.loads(w["messages"][1]["content"]) == json.loads(
                prior["wire"]["messages"][1]["content"]
            )
            manifest[task] = {
                **case,
                "arms": {
                    "required": dict(
                        hash=digest(obj),
                        upper=len(json.dumps(w, ensure_ascii=False).encode())
                        + w["max_tokens"]
                        + 2048,
                    )
                },
            }
            save(OUT / task / "required/input.json", obj)
        updated = {
            **original,
            "version": V,
            "stage": "Independent six-call format followup after the paired replay",
            "cases": manifest,
        }
        if (ART / "protocol.json").exists() and read(ART / "protocol.json") != updated:
            raise ValueError("Frozen followup changed")
        save(ART / "protocol.json", updated)
        return
    evidence = ROOT / "artifacts/osa-evidence-v254"
    reports = read(evidence / "report-use-replay.json")
    records = read(evidence / "postrun-evidence.json")["historical_A1_opportunities"]
    public = {
        x["instance_id"]: x["problem_statement"]
        for x in map(
            json.loads,
            (ROOT / "runs/benchmark-intake-20261130/public/SWE-bench_Verified/test.jsonl")
            .read_text()
            .splitlines(),
        )
    }
    sources = {}
    for task in sorted({r["task"] for r in records}):
        rows = [r for r in records if r["task"] == task and r["candidates"]]
        f = min(
            (ROOT / r["source"] for r in rows),
            key=lambda p: (p.parts[-7], int(p.parent.name), str(p)),
        )
        sources[task] = f
    sources["sympy__sympy-11618"] = (
        queue.RUN
        / "generation/osa-evidence-v254/v3/sympy__sympy-11618/episode/decisions/0070/state.json"
    )
    manifest = {}
    for task, f in sources.items():
        st = read(f)
        step = int(f.parent.name)
        st["project_graph"].setdefault("issue_source", {"text": public[task]})
        matched = []
        for m in (
            reports.get(f.parts[-7] + "/" + task, []) if f.parts[-6] in {"v3", "coverage"} else []
        ):
            if m["formed"] > step:
                continue
            assert all(c["source"] == m["claims"][0]["source"] for c in m["claims"])
            matched.append(
                dict(
                    sequence=m["sequence"],
                    producer=m["producer"],
                    recipient=m["recipient"],
                    source=m["claims"][0]["source"],
                    requirements=sorted({c["requirement"] for c in m["claims"]}),
                    delivered=True,
                    read=any(s <= step for s in m["reads"]),
                    referenced=any(x["step"] <= step for x in m["uses"]),
                    accepted_on_same_version=any(s <= step for s in m["same_version_accepted"]),
                    requirement_satisfied="unknown",
                )
            )
        item = manifest[task] = dict(
            source=str(f.relative_to(ROOT)),
            source_sha256=sha256(f.read_bytes()).hexdigest(),
            step=step,
            menu=len(st["candidates"]),
            arms={},
        )
        for label, policy in [("old", base), ("revised", revised)]:
            state = deepcopy(st)
            if label == "revised":
                revised.correct_roles(state)
                state["project_graph"].setdefault("work_review", {})["matched_reports"] = matched
            wire = policy.wire(state)
            assert wire["model"] == "deepseek-flash" and not wire["stream"]
            upper = len(json.dumps(wire, ensure_ascii=False).encode()) + wire["max_tokens"] + 2048
            obj = dict(state=state, wire=wire)
            item["arms"][label] = dict(hash=digest(obj), upper=upper)
            save(OUT / task / label / "input.json", obj)
    protocol = dict(
        version=V,
        scope="Six paired independent single decisions, no worker execution; no hidden outcomes in requests",
        metrics=[
            "tool_call_valid",
            "compiled_choice",
            "operational_evidence",
            "public_example_vs_test_expectation",
        ],
        cap_nanoyuan=cap,
        cases=manifest,
    )
    path = ART / "protocol.json"
    if path.exists() and read(path) != protocol:
        raise RuntimeError("Frozen protocol differs")
    save(path, protocol)


def run_one(task, label, spec):
    dest = OUT / task / label
    obj = read(dest / "input.json")
    assert digest(obj) == spec["hash"]
    meter = queue.Meter(dict(instance_id=task, index=0), label, spec["upper"], version=V, cap=cap)
    rid = f"{V}/{task}/{label}"
    transport = DirectHTTPS(load_api_key(ROOT / ".env"), timeout_seconds=180)
    meter.reserve(meter.slot, rid, spec["upper"])
    body = transport.request("POST", "/chat/completions", obj["wire"])
    save(dest / "response.json", body)
    usage = meter.settle(rid, body)
    result = dict(usage=usage, valid=False)
    try:
        (call,) = body["choices"][0]["message"]["tool_calls"]
        assert call["function"]["name"] == "activate_organization"
        args = json.loads(call["function"]["arguments"])
        policy = always if label == "required" else base if label == "old" else revised.previous
        proposal = compile_intent(obj["state"], policy.intent(obj["state"], args))
        result.update(
            valid=True,
            choice=proposal["decision"],
            assessment=proposal["assessment"],
            expected=proposal["expected_contribution"],
            plan=proposal["execution_plan"],
        )
    except Exception as ex:
        result["error"] = str(ex).splitlines()[0]
    save(dest / "result.json", result)
    return result


def execute():
    plan = read(ART / "protocol.json")
    with queue.db() as db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("select 1 from calls where method like ?", (V + "/%",)).fetchone():
            raise RuntimeError("Attempt identities already consumed")
        amounts = {
            t: sum(z["upper"] * 8000 for z in c["arms"].values()) for t, c in plan["cases"].items()
        }
        if db.execute("select sum(amount) from calls").fetchone()[0] + sum(amounts.values()) > cap:
            raise RuntimeError("Whole experiment not affordable")
        for task, amount in amounts.items():
            db.execute(
                "insert into calls values(?,?,?,'block_hold',0,?,NULL)",
                (queue.hold(task, V), V + "/hold", task, amount),
            )
    results = {}
    try:
        with ThreadPoolExecutor(4) as pool:
            jobs = {
                pool.submit(run_one, t, a, z): (t, a)
                for t, c in plan["cases"].items()
                for a, z in c["arms"].items()
            }
            for f in as_completed(jobs):
                t, a = jobs[f]
                try:
                    r = f.result()
                except Exception as exc:
                    r = {"technical_unknown": repr(exc)}
                results.setdefault(t, {})[a] = r
    finally:
        with queue.db() as db:
            db.execute(
                "update calls set status='released',amount=0 where method=? and status='block_hold'",
                (V + "/hold",),
            )
    save(ART / "results.json", results)


if __name__ == "__main__":
    {"freeze": freeze, "execute": execute}[sys.argv[1]]()
