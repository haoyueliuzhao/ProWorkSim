"""Counterbalanced decision-only test. One shared immutable public packet per task; three pairs."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from importlib import import_module
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_osa_coverage_pair as queue
from proworksim import software_osa_plan_v254_2 as old
from proworksim.software_organization_intent_v248_6 import compile_intent
from proworksim.software_benchmark_deepseek_api_v055 import load_api_key
from proworksim.software_benchmark_deepseek_api_v203_2_3 import DirectHTTPS

POLICIES = {
    "v256": "software_osa_verification_v255",
    "v256-1": "software_osa_verification_v255_1",
    "v256-2": "software_osa_bound_choice_v255_2",
    "v256-3": "software_osa_preflight_v255_3",
    "v256-4": "software_osa_verification_v255_4",
    "v256-5": "software_osa_reference_v255_5",
    "v256-5-1": "software_osa_source_binding_v255_5_1",
    "v256-6": "software_osa_primary_v256_6",
}
selectors = [a.removeprefix("--") for a in sys.argv[2:]]
if len(selectors) > 1 or (selectors and selectors[0] not in POLICIES):
    raise SystemExit("Choose exactly one registered v256 protocol")
release = selectors[0] if selectors else "v256"
new = import_module("proworksim." + POLICIES[release])
V = "osa-verification-" + release
ART = queue.ROOT / "artifacts" / V
OUT = queue.RUN / "generation" / V
read = lambda f: json.loads(f.read_bytes())


def save(p, o):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(o, indent=2, ensure_ascii=False) + "\n")


def digest(obj):
    return sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def freeze():
    if (ART / "protocol.json").exists():
        raise ValueError("Already frozen")
    if release != "v256":
        original = "osa-verification-v256"
        parent = queue.ROOT / "artifacts" / original
        plan = read(parent / "protocol.json")
        plan.update(
            version=V,
            source_protocol=original,
            amendment="Fresh paired replicates; unchanged public packets, order, original gates and baseline. B uses v255.1.",
            policy_sha256={
                m.__name__: sha256(Path(m.__file__).read_bytes()).hexdigest() for m in (new, old)
            },
        )
        if release == "v256-2":
            plan["amendment"] = (
                "Separate regression run after v256.1: pre-bound legal choices. Same 12 states, fresh A and B replicates; original gates."
            )
        if release == "v256-3":
            plan["amendment"] = (
                "First-tool permission and scalar-oracle preflight. Same state panel, fresh paired replicates, original gates."
            )
        if release == "v256-6":
            plan["amendment"] = (
                "Primary behavioral check, finite source selector, isolated optional controls and version-bound executed public evidence."
            )
            plan["secondary_analysis"] = (
                "Old formal compile gate counts only complete plans with no deferred checks. "
                "Report primary dispatchability, deferred rows, typed sources, costs and every failure separately. "
                "Review the primary check of all 36 B replies against the public issue for direction, same input "
                "and independent comparator, including non-compiling replies when legible. SDK fixture execution "
                "and decision-only model outputs are distinct endpoints."
            )
            controls = read(ART / "regression.json")["sdk"]
        elif release in {"v256-4", "v256-5", "v256-5-1"}:
            plan["amendment"] = (
                "Pair each input with a public quotation or pending independent reference; the controller binds "
                "the verification deliverable for all choices. Same states, original gates, fresh paired decisions."
            )
            controls = read(ART / "regression.json")["sdk"]
            if release in {"v256-5", "v256-5-1"}:
                plan["amendment"] += (
                    " Select the public expected-behavior section by line ID or give an independent derivation."
                )
                plan["secondary_analysis"] = (
                    "All 12 states, all first responses. Compare states with and without selectable "
                    "source passages, count reference types, assess same-input independent checks and "
                    "report mixed valid/invalid rows separately from the unchanged whole-plan gate."
                )
                if release == "v256-5-1":
                    plan["amendment"] += (
                        " The wire is identical to v256.5. Resolve exact menu labels as the same source; unbound citations remain invalid."
                    )
        elif release == "v256-3":
            controls = read(queue.ROOT / "artifacts/osa-preflight-v256-3/regression.json")["sdk"][
                "actual_worker_steps"
            ]
        elif release == "v256-2":
            controls = read(parent.with_name("osa-verification-v256-1") / "sdk-dispatch-bound.json")
        else:
            controls = read(parent / "sdk-dispatch-revision.json")
        assert {r["choice"] for r in controls} == {"CHANGE", "KEEP", "ABSTAIN"}
        for case in plan["cases"]:
            task = case["task"]
            state = read(queue.RUN / "generation" / original / task / "state.json")
            assert digest(state) == case["state_hash"]
            save(OUT / task / "state.json", state)
            wires = {a: p.wire(state) for a, p in (("A", old), ("B", new))}
            assert digest(wires["A"]) == case["specs"]["A"]["hash"]
            assert wires["A"]["messages"][-1] == wires["B"]["messages"][-1]
            for arm, w in wires.items():
                case["specs"][arm] = dict(
                    hash=digest(w),
                    bound=len(json.dumps(w, ensure_ascii=False).encode()) + w["max_tokens"] + 2048,
                )
                save(OUT / task / (arm + "-wire.json"), w)
        save(ART / "sdk-dispatch.json", controls)
        save(ART / "protocol.json", plan)
        return
    records = read(queue.ROOT / "artifacts/osa-decision-v254-2/protocol.json")["cases"]
    d = queue.RUN / "generation"
    rows = [
        ("A1", queue.ROOT / records[k]["source"])
        for k in (
            "astropy__astropy-12907",
            "astropy__astropy-13033",
            "scikit-learn__scikit-learn-13135",
            "sympy__sympy-12481",
        )
    ]
    for kind, v, arm, t, step in [
        ("A4", "osa-evidence-v254", "v3", "sympy__sympy-11618", 70),
        ("A4", "osa-evidence-v254", "v3", "scikit-learn__scikit-learn-10844", 15),
        ("A4", "osa-yield-v250", "coverage", "django__django-11133", 19),
        ("A4", "osa-yield-v250", "coverage", "pydata__xarray-7393", 44),
        ("normal", "osa-contract-v252", "coverage", "pydata__xarray-3095", 34),
        ("normal", "osa-contract-v252", "coverage", "sphinx-doc__sphinx-10323", 75),
        ("normal", "osa-yield-v250", "coverage", "matplotlib__matplotlib-13989", 56),
        ("normal", "osa-yield-v250", "coverage", "pallets__flask-5014", 30),
    ]:
        rows.append((kind, d / v / arm / t / "episode/decisions" / f"{step:04d}" / "state.json"))
    pubs = {
        x["instance_id"]: x["problem_statement"]
        for x in map(
            json.loads,
            (queue.ROOT / "runs/benchmark-intake-20261130/public/SWE-bench_Verified/test.jsonl")
            .read_text()
            .splitlines(),
        )
    }
    reports = read(queue.ROOT / "artifacts/osa-evidence-v254/report-use-replay.json")
    cases = []
    for index, (kind, f) in enumerate(rows):
        task = f.parents[3].name
        step = int(f.parent.name)
        v0 = f.parts[-7]
        s = read(f)
        graph = s["project_graph"]
        graph["issue_source"] = {"text": pubs[task]}
        # Old P2.2 snapshots omit the quoted public behavior; bind it to the observed test version.
        for t, work in s["obligation_graph"].items():
            if work.get("behavior_checks"):
                checks = work["behavior_checks"]
                if any(not b.get("target_source") for b in checks):
                    ep = f.parents[2]
                    cut = read(d / v0 / "checkpoints" / task / "eligibility.json")["coverage"][
                        "activity"
                    ]["step"]
                    outcomes = read(ep / "boundary.json")["outcomes"][: step - cut]
                    edits = [
                        ev["response"]["result"]["source_reference"]
                        for ev in outcomes
                        if ev.get("worker_id") == work["owner"]
                        and (ev.get("decision") or {}).get("action") in new.old.EDITS
                        and (ev.get("response") or {}).get("ok")
                        and ev["response"]["result"].get("source_reference")
                    ]
                    assert edits, (task, step)
                    for b in checks:
                        b.setdefault("target_source", edits[-1])
                continue
            source = graph.get("test", {}).get("reference")
            assert source and graph["test"]["package"] == t
            work["behavior_checks"] = [
                dict(
                    requirement_id=k,
                    public_quote=q,
                    target_source=source,
                    verification_status="observed_failing_test_semantics_unknown",
                )
                for k, q in zip(
                    s["organization_graph"]["work"][t]["scope"], pubs[task].split("\n", 1)
                )
                if q.strip()
            ]
        idx = {}
        for m in (
            reports.get(f.parts[-7] + "/" + task, []) if f.parts[-6] in {"coverage", "v3"} else []
        ):
            if m["formed"] > step:
                continue
            prior = [
                n
                for n, record in idx.items()
                if record["recipient"] == m["recipient"]
                and record["explicit_reads"]
                and min(record["explicit_reads"]) < m["formed"]
                and any(
                    a["receipt"] == b["receipt"] and a["requirement"] == b["requirement"]
                    for a in record["claims"]
                    for b in m["claims"]
                )
            ]
            idx["msg:" + str(m["sequence"])] = dict(
                producer=m["producer"],
                recipient=m["recipient"],
                claims=m["claims"],
                delivered=True,
                explicit_reads=[n for n in m["reads"] if n <= step],
                references=[z for z in m["uses"] if z["step"] <= step],
                same_version_acceptances=[n for n in m["same_version_accepted"] if n <= step],
                semantic_validation="unknown",
                recipient_prior_knowledge=prior or "unknown",
            )
        graph["decision_context"] = {
            "public_report_index": idx,
            "missing_history": "unknown",
            "remaining_work_estimate": "unknown",
        }
        available = new.targets(s)
        assert available
        specs = {}
        for arm, policy in [("A", old), ("B", new)]:
            w = policy.wire(s)
            specs[arm] = dict(
                hash=digest(w),
                bound=len(json.dumps(w, ensure_ascii=False).encode()) + w["max_tokens"] + 2048,
            )
            save(OUT / task / (arm + "-wire.json"), w)
        assert json.loads(old.wire(s)["messages"][-1]["content"]) == json.loads(
            new.wire(s)["messages"][-1]["content"]
        )
        save(OUT / task / "state.json", s)
        cases.append(
            dict(
                task=task,
                stratum=kind,
                source=str(f.relative_to(queue.ROOT)),
                step=step,
                state_hash=digest(s),
                specs=specs,
                orders=[["A", "B"] if (index + j) % 2 == 0 else ["B", "A"] for j in range(3)],
            )
        )
    assert len({r["task"] for r in cases}) == 12
    save(
        ART / "protocol.json",
        dict(
            version=V,
            cases=cases,
            cap=read(queue.ROOT / "artifacts/osa-evidence-v254/protocol.json")["cap_nanoyuan"],
            preregistration=dict(
                valid=">=35 of 36 B outputs compile; all planned calls retained",
                obligation=">=85% correct public obligation",
                first_action=">=85% appropriate first action",
                outcome_coverage=">=85% substantively distinguish correct, wrong, exception, not run and infra; field presence alone insufficient",
                normal="no increase in unsupported changes on paired normal sites",
                evidence="no nonexistent, inaccessible or stale evidence presented as current",
                inference="Equal task weights; majority and per-repetition results retained. No launch of v257 with failed or unreviewed gate.",
            ),
        ),
    )


def run_case(args):
    case, rep, cap = args
    task = case["task"]
    folder = OUT / task
    state = read(folder / "state.json")
    assert digest(state) == case["state_hash"]
    for arm in case["orders"][rep]:
        dest = folder / f"r{rep + 1}" / arm
        w = read(folder / (arm + "-wire.json"))
        spec = case["specs"][arm]
        assert digest(w) == spec["hash"]
        meter = queue.Meter(
            dict(instance_id=task, index=rep),
            f"{arm}-r{rep + 1}",
            spec["bound"],
            version=V,
            cap=cap,
        )
        rid = f"{V}/{task}/{rep}/{arm}"
        z = dict(valid=False)
        try:
            meter.reserve(meter.slot, rid, spec["bound"])
            body = DirectHTTPS(load_api_key(queue.ROOT / ".env"), timeout_seconds=180).request(
                "POST", "/chat/completions", w
            )
            save(dest / "response.json", body)
            z["usage"] = meter.settle(rid, body)
            (call,) = body["choices"][0]["message"]["tool_calls"]
            if call["function"]["name"] != "activate_organization":
                raise ValueError("Wrong tool")
            proposal = json.loads(call["function"]["arguments"])
            z["answer"] = proposal
            if release == "v256-6" and arm == "B":
                normalized, contract = new.prepare(state, proposal)
                compiled = compile_intent(state, new.preflight.intent(state, normalized))
                z.update(
                    valid=not contract["deferred"],
                    dispatchable=True,
                    action=compiled["decision"]["action"],
                    contract=contract,
                )
                if contract["deferred"]:
                    z["error"] = "Auxiliary checks deferred; strict plan incomplete"
            else:
                compiled = compile_intent(
                    state, (old if arm == "A" else new).intent(state, proposal)
                )
                z.update(valid=True, action=compiled["decision"]["action"])
        except Exception as error:
            z["error"] = str(error).splitlines()[0][:500]
        save(dest / "result.json", z)


def execute():
    plan = read(ART / "protocol.json")
    if not (ART / "sdk-dispatch.json").is_file():
        raise ValueError("Missing SDK gate")
    limits = {
        c["task"]: 3 * sum(s["bound"] * 8000 for s in c["specs"].values()) for c in plan["cases"]
    }
    with queue.db() as db:
        db.execute("begin immediate")
        if db.execute("select 1 from calls where method like ?", (V + "/%",)).fetchone():
            raise ValueError("Batch already consumed")
        if (
            sum(limits.values()) + db.execute("select sum(amount) from calls").fetchone()[0]
            > plan["cap"]
        ):
            raise ValueError("Insufficient batch reservation")
        for task, n in limits.items():
            db.execute(
                "insert into calls values(?,?,?,'block_hold',0,?,null)",
                (queue.hold(task, V), V + "/hold", task, n),
            )
    try:
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(run_case, [(c, r, plan["cap"]) for r in range(3) for c in plan["cases"]]))
    finally:
        with queue.db() as db:
            db.execute(
                "update calls set amount=0,status='released' where method=? and status='block_hold'",
                (V + "/hold",),
            )
    results = {
        c["task"]: {
            a: [read(OUT / c["task"] / f"r{r}" / a / "result.json") for r in (1, 2, 3)]
            for a in ("A", "B")
        }
        for c in plan["cases"]
    }
    save(ART / "results.json", results)


if __name__ == "__main__":
    {"freeze": freeze, "execute": execute}[sys.argv[1]]()
