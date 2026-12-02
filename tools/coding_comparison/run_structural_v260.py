"""Paired OSA menu experiment on public historical prefixes and SDK mechanism controls."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import json
import sys

from jsonschema import ValidationError
from proworksim import software_osa_structural_v260 as policy
from proworksim.software_fixed_organization_clone_v131 import clone_function
from proworksim.software_membership_v247 import World
from proworksim.software_organization_performance_v214 import BundleCache
from proworksim.storage import Store

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import run_refine_v257 as parent
from run_refine_v257 import read, save, digest
from run_dynamic_panel_v248 import Signals

V = "osa-structural-v260"
ROOT = parent.q.ROOT
ART = ROOT / "artifacts" / V
OUT = parent.q.RUN / "generation" / V
api = clone_function(parent.api, {**parent.api.__globals__, "V": V, "OUT": OUT})
ARMS = ("existing", "expanded")


def observed_single(case):
    st = read(parent.PARENT / case["task"] / "state.json")
    assert digest(st) == case["state_hash"]
    src = ROOT / case["source"]
    checkpoint = src.parents[5] / "checkpoints" / case["task"] / "eligibility.json"
    cut = read(checkpoint)["coverage"]["activity"]["step"]
    prefix = read(src.parents[2] / "boundary.json")["outcomes"][: case["step"] - cut]
    assert len(prefix) == case["step"] - cut
    graph = st["organization_graph"]
    versions = {
        t: w["behavior_checks"][0]["target_source"] for t, w in st["obligation_graph"].items()
    }
    patches, handed, active = {}, {}, {}
    available = {m for m, status in graph["members"].items() if status == "live"}
    for e in prefix:
        a = e.get("decision") or {}
        r = e.get("response") or {}
        if not r.get("ok"):
            continue
        op, args, actor, value = (
            a.get("action"),
            a.get("arguments") or {},
            e["worker_id"],
            r.get("result") or {},
        )
        if op == "begin_work":
            active[actor] = args["task_id"]
        elif op == "staff_done":
            available.discard(actor)
        elif op == "fix_patch" and value.get("patch_id"):
            patches[value["patch_id"]] = (value, args["task_ids"])
        elif op == "handoff_patch" and value.get("patch_id") in patches:
            patch, tasks = patches[value["patch_id"]]
            if patch["author"] != actor:
                continue
            for t in tasks:
                if versions.get(t) == patch["source_reference"]:
                    handed[t, value["patch_id"], value["recipient"]] = dict(
                        task=t,
                        patch=value["patch_id"],
                        author=actor,
                        recipient=value["recipient"],
                        source=patch["source_reference"],
                        sequence=value["handoff_sequence"],
                        adopted=False,
                        exact_tree=False,
                    )
        elif op == "integrate_patch":
            for h in handed.values():
                if h["patch"] == value.get("patch_id") and h["recipient"] == actor:
                    h["adopted"] = True
                    # Never infer a still-identical tree from a past merge.
    facts = dict(
        available=sorted(available),
        active_work=active,
        owner_versions=versions,
        handoffs=list(handed.values()),
        pending_transfers=[],
        handover_orders=[],
        final_submitter=policy.FINAL_OWNER,
        evidence_scope="Frozen public packet plus successful suffix receipts only through this decision. "
        "Unseen pending offers or adoption cannot establish an executable ownership transfer.",
    )
    return st, facts


def multiple(row):
    folder = ROOT / f"runs/software-benchmark-v222/paired4-r1/task-{row['index']:02d}/PREFIX"
    saved = read(folder / "decision-state.json")
    view = read(folder / "dynamic-final.json")
    assert saved["graph"]["work"].keys() == view["work"].keys()
    world_dir = folder / "checkpoint/world"
    # Read source objects from the archive. The new controller namespace exists only in memory.
    w = World.__new__(World)
    w.state = read(world_dir / "control/state.json")
    disk = Store(world_dir)
    w.store = SimpleNamespace(load=lambda: w.state, version_path=disk.version_path)
    w._reads = []
    w._writes = []
    w.bundle_cache = BundleCache()
    sw = w._software()
    assert "membership_v247" not in sw
    sw["membership_v247"] = dict(roles={}, paused=[], priority=[], receipts={}, version=0)
    assert w.dynamic()["active_work"] == view["active_work"]
    from proworksim.software_sdk_resume_v203_3_2 import decode

    packed = dict(read(folder / "checkpoint/state.json")["__dict__"])
    team = decode(packed["team_state"])
    records = list(team["records"].values())
    assert not any(r["status"] in {"reserved", "attempting"} for r in records)
    runtime_fields = dict(packed["runtime"]["__dict__"])
    counters = dict(
        available_tokens=saved["team_remaining_tokens"],
        held_tokens=0,
        remaining_attempts=team["limits"]["max_attempts"]
        - sum(bool(r.get("attempt_started")) for r in records),
        remaining_decisions=team["limits"]["max_decisions"] - len(records),
    )
    rt = SimpleNamespace(
        stopped=decode(runtime_fields["stopped"]),
        work_ended=decode(runtime_fields["work_ended"]),
        opportunities=runtime_fields["opportunities"],
        team_budget=SimpleNamespace(snapshot=lambda: counters),
    )
    out = OUT / "projection" / row["instance_id"]
    out.mkdir(parents=True, exist_ok=True)
    ob = policy.Observer(None, "coverage", 5)
    ob.attach(w, rt, row, out, Signals(), {"problem_statement": row["public_problem"]})
    facts = policy.current_facts(w, rt)
    facts["scope_descriptions"] = {t: sw["tasks"][t]["description"] for t in saved["graph"]["work"]}
    s = policy.prior.public_state(
        w,
        rt,
        dict(
            coverage=ob.envelope("historical two-package prefix"),
            project_relations=saved["project_relations"],
        ),
        "O-FIXED",
    )
    assert set(s["organization_graph"]["work"]) == set(saved["graph"]["work"])
    for c in policy.extend(s, facts)["candidates"].values():
        if c.get("family"):
            policy.validate(w, rt, "O-FIXED", c)
    return s, facts


def freeze():
    if (ART / "protocol.json").exists():
        raise ValueError("Experiment already frozen")
    source = read(ROOT / "artifacts/osa-verification-v256-6/protocol.json")
    panel = []
    for case in source["cases"]:
        panel.append(
            (
                case["task"],
                case["stratum"],
                "single",
                *observed_single(case),
                dict(path=case["source"], opportunity=case["step"], state_hash=case["state_hash"]),
            )
        )
    for row in read(ROOT / "artifacts/software-benchmark-v222/protocol-r1/candidate-tasks.json")[
        "rows"
    ]:
        p = f"runs/software-benchmark-v222/paired4-r1/task-{row['index']:02d}/PREFIX/decision-state.json"
        panel.append(
            (
                row["instance_id"],
                "two_packages",
                "multiple",
                *multiple(row),
                dict(path=p, sha256=sha256((ROOT / p).read_bytes()).hexdigest()),
            )
        )
    for p in sorted((OUT / "sdk-states").glob("*.json")):
        full = read(p)
        facts = full["project_graph"].pop("structural_facts")
        full["candidates"] = {k: c for k, c in full["candidates"].items() if not c.get("family")}
        panel.append(
            ("sdk-" + p.stem, p.stem, "fixture", full, facts, dict(path=str(p.relative_to(ROOT))))
        )
    assert Counter(case[2] for case in panel) == {"single": 12, "multiple": 4, "fixture": 5}
    packets = {}
    for task, stratum, kind, st, facts, origin in panel:
        pair = {}
        for arm in ARMS:
            s = policy.extend(st, facts, expanded=(arm == "expanded"))
            save(OUT / "states" / task / (arm + ".json"), s)
            wire = policy.wire(s)
            assert (
                len(json.dumps(wire, ensure_ascii=False).encode()) + wire["max_tokens"] + 2048
                <= parent.MAX_BOUND
            )
            pair[arm] = dict(
                state_hash=digest(s),
                request_hash=digest(wire),
                count=len(s["candidates"]),
                families=dict(
                    Counter(c.get("family", "existing") for c in s["candidates"].values())
                ),
                dimensions=dict(
                    Counter(
                        d
                        for c in s["candidates"].values()
                        for d in {o["dimension"] for o in c["operations"]}
                    )
                ),
            )
        packets[task] = dict(kind=kind, stratum=stratum, origin=origin, arms=pair)
    code = [Path(__file__), Path(policy.__file__), HERE / "check_structural_v260.py"]
    save(
        ART / "protocol.json",
        dict(
            version=V,
            cap=source["cap"],
            model="deepseek-flash",
            thinking=False,
            design="One independently sampled structural decision per state and arm. Same v256.6 verification work orders, structural order schema, prompt, graph facts and budget; only available organization candidates differ. No rewrites. Balanced arm order. Single: all twelve v256.6 prefixes. Multiple: all four v222 PREFIX checkpoints ported read-only to the same fixed-size policy. Fixture states are analyzed separately. No final benchmark score is an input.",
            endpoints="Availability by dimension and family; parsed/compiled choices; selection of new families including KEEP/ABSTAIN and unknowns in the planned denominator; actual supplier usage. Scripted SDK transitions separately test availability, authority, execution and test outcome.",
            bounds=dict(
                calls=2 * len(panel),
                parallelism=4,
                max_request_tokens=parent.MAX_BOUND,
                worst_yuan=2 * len(panel) * parent.MAX_BOUND * 8 / 1_000_000,
            ),
            code_sha256={
                str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in code
            },
            cases=packets,
        ),
    )


def run():
    plan = read(ART / "protocol.json")
    for path, sha in plan["code_sha256"].items():
        assert sha256((ROOT / path).read_bytes()).hexdigest() == sha, path

    def trial(task, arm):
        s = read(OUT / "states" / task / (arm + ".json"))
        wire = policy.wire(s)
        spec = plan["cases"][task]["arms"][arm]
        assert digest(s) == spec["state_hash"] and digest(wire) == spec["request_hash"]
        body = api(task, arm, task + "/" + arm, wire, plan["cap"])
        args, _, err = parent.policy.read_tool(body, "activate_organization")
        result = dict(
            task=task,
            arm=arm,
            kind=plan["cases"][task]["kind"],
            tokens=body["usage"]["total_tokens"],
            compiled=False,
        )
        try:
            if err:
                raise ValueError(err)
            full = policy.compile_choice(s, args)
            cid = full["decision"]["candidate_id"]
            result.update(
                compiled=True,
                action=full["decision"]["action"],
                choice=cid,
                family=s["candidates"].get(cid, {}).get("family"),
                reason=full["decision"]["reason"],
                evidence=full["assessment"]["evidence_refs"],
            )
        except (ValueError, KeyError, TypeError, ValidationError) as exc:
            result["error"] = str(exc).splitlines()[0][:450]
        return result

    jobs = [
        (task, a)
        for i, task in enumerate(plan["cases"])
        for a in (ARMS if i % 2 == 0 else ARMS[::-1])
    ]
    rows = []
    with ThreadPoolExecutor(4) as pool:
        futures = {pool.submit(trial, t, a): (t, a) for t, a in jobs}
        for fut in as_completed(futures):
            t, a = futures[fut]
            try:
                rows.append(fut.result())
            except Exception as exc:
                rows.append(
                    dict(
                        task=t,
                        arm=a,
                        kind=plan["cases"][t]["kind"],
                        compiled=False,
                        technical_unknown=type(exc).__name__ + ": " + str(exc)[:450],
                    )
                )
            print(t, a, len(rows), flush=True)
    with parent.q.db() as db:
        charges = db.execute(
            "select method,status,count(*),sum(tokens),sum(amount) from calls where method like ? group by method,status",
            (V + "/%",),
        ).fetchall()
    save(
        ART / "decisions.json",
        dict(rows=sorted(rows, key=lambda r: (r["task"], r["arm"])), ledger=charges),
    )


if __name__ == "__main__":
    {"freeze": freeze, "run": run}[sys.argv[1]]()
