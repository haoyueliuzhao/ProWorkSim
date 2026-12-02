"""Check full issue visibility and a package-status work order at two actual model boundaries."""

import json
from pathlib import Path
import sys

from jsonschema import Draft202012Validator

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import run_workflow_v261 as trial
from proworksim import software_coding_workflow as live
from proworksim.software_context_builder_v230 import identity, object_text
from proworksim.software_membership_v247 import POOL

ROOT, read, save, cash = trial.ROOT, trial.read, trial.save, trial.cash
ART = trial.ART / "release-checks"
OUT = cash.RUN / "generation/osa-workflow-release-v261-1"
V = OUT.name


def fresh_worker():
    rows = sorted(
        read(ROOT / "artifacts/coding-baselines-25-20261130/osa-retest.json")["rows"],
        key=lambda r: r["instance_id"],
    )
    root = cash.RUN / "generation/osa-closeout25-v1/OSA-closeout"
    proof, sample = [], None
    for row in rows:
        ep = root / row["instance_id"] / "episode"
        # Use the first dispatch in event time and its raw/annotated pair, never official results.
        p = min(
            (ep / "telemetry/worker").glob("*/original.json"), key=lambda f: f.stat().st_mtime_ns
        )
        original = read(p)
        meta = read(p.with_name("manifest.json"))
        actor = next(
            obj["observation"]["actor_id"]
            for msg in original["messages"]
            if (obj := object_text(msg.get("content") or "") or {}).get("observation")
        )
        original["tools"] = trial.world.declarations(original["tools"], full=True)
        args = (actor, "worker", meta["org_graph_version"], (), set(POOL[:2]), True)
        shown, _ = live.project(original, *args)
        previous, _ = trial.view.project(original, *args)
        issue = read(Path(row["configuration"]["path"]))["public_task"]["problem_statement"]

        def has_issue(wire):
            return any(
                issue in obj.get("role_task", "")
                for msg in wire["messages"]
                if isinstance(obj := object_text(msg.get("content") or ""), dict)
            )

        assert has_issue(original) and has_issue(shown), row["instance_id"]
        proof.append(
            dict(
                task=row["instance_id"],
                original_contains_issue=True,
                frozen_view_contains_entire_issue=has_issue(previous),
                current_view_contains_entire_issue=True,
            )
        )
        if sample is None:
            sample = (row, actor, shown, p)
    return proof, sample


def osa_order():
    case = "sympy__sympy-13615"
    root = trial.OUT / case / "full/episode/decisions"
    packet = next(
        p
        for p in sorted(root.glob("*/state.json"))
        if any(
            c.get("family") == "delegate_with_prerequisite" for c in read(p)["candidates"].values()
        )
    )
    state = read(packet)
    req = live.wire(state)
    data = json.loads(req["messages"][1]["content"])
    c = next(c for c in data["candidates"] if c.get("family") == "delegate_with_prerequisite")
    assert c["first_tool"] == "dynamic_status" and c["worker_arguments"]["view"] == "package"
    dispatch = "Verification work order fixture\n" + json.dumps(
        {"first_tool": "work_readiness", "target": "public-package"}
    )
    current = json.loads(live.current_order(dispatch).split("\n", 1)[1])
    assert current["first_tool"] == "dynamic_status" and current["status_view"] == "package"
    task = read(trial.ART / case / "protocol.json")["task"]
    return task, POOL[0], req, packet


def packets():
    evidence, worker = fresh_worker()
    osa = osa_order()
    return evidence, {"worker": worker, "osa": osa}


def run(paid):
    M = trial.base.repair.first.M
    evidence, probes = packets()
    tok = ROOT / "runs/software-benchmark-v055/tokenizer-r1/manifest.json"
    counter = M.OfficialDeepSeekCounter(
        tok, manifest_sha256=trial.sha256(tok.read_bytes()).hexdigest()
    )
    plan = read(trial.ART / "protocol.json")
    cap = plan["cash_cap"]
    limits = {
        k: counter.measure(w)["prompt_tokens"] + w["max_tokens"]
        for k, (_, _, w, _) in probes.items()
    }
    reg = dict(
        scope="25 archived fresh-task inputs and one actual Worker request plus one OSA request; single-step interface check, outputs never acted on or scored.",
        frozen_trial_commit="61da9e2",
        cash_cap=cap,
        selection="First alphabetically of the original 25 for the Worker, earliest SymPy v261 decision offering a package-readiness action for OSA.",
        packets={
            k: dict(
                task=r["instance_id"],
                source=str(p.relative_to(ROOT)),
                wire_sha256=identity(w),
                limit=limits[k],
            )
            for k, (r, _, w, p) in probes.items()
        },
        code={
            str(p.relative_to(ROOT)): trial.sha256(p.read_bytes()).hexdigest()
            for p in (Path(live.__file__), Path(__file__), ROOT / "tools/run_managed_coding.py")
        },
    )
    if not paid:
        save(ART / "fresh-issue-visibility.json", evidence)
        save(ART / "protocol.json", reg)
        print(len(evidence), sum(r["frozen_view_contains_entire_issue"] for r in evidence), limits)
        return
    assert reg == read(ART / "protocol.json")
    responses = {}
    for role, (row, actor, wire, path) in probes.items():
        ver = V + "/" + role
        admission = trial.clone_function(cash.admit_block, {**vars(cash), "LIMIT": limits[role]})
        if not admission(row["instance_id"], arms=1, version=ver, cap=cap):
            raise RuntimeError("Insufficient existing ledger balance")
        meter = cash.Meter(row, role, limits[role], version=ver, cap=cap)
        try:
            meter.admit(meter.slot, limits[role])
            transport = M.DirectHTTPS(M.load_api_key(ROOT / ".env"), timeout_seconds=180)
            backend = M.Backend(
                OUT / role,
                meter,
                meter.slot,
                counter,
                transport,
                {t["function"]["name"] for t in wire["tools"]},
                members=POOL,
            )
            body = backend.post(
                "/chat/completions",
                dict(
                    team_slot_id=meter.slot,
                    request_id=meter.slot + ":release",
                    member_id=actor,
                    usage_id="agent",
                    wire=wire,
                ),
            )
            calls = body["choices"][0]["message"].get("tool_calls") or []
            name, error, choice = None, None, None
            try:
                (call,) = calls
                name = call["function"]["name"]
                args = json.loads(call["function"]["arguments"])
                schema = next(
                    t["function"]["parameters"]
                    for t in wire["tools"]
                    if t["function"]["name"] == name
                )
                Draft202012Validator(schema).validate(args)
                choice = args.get("choice")
            except (ValueError, KeyError, StopIteration) as ex:
                error = str(ex)[:300]
            except Exception as ex:
                error = type(ex).__name__ + ": " + str(ex)[:300]
            responses[role] = dict(
                function=name,
                choice=choice,
                schema_valid=error is None,
                error=error,
                total_tokens=body["usage"]["total_tokens"],
                wire_sha256=identity(wire),
            )
        finally:
            with cash.db() as db:
                db.execute(
                    "update calls set status='released',amount=0 where id=? and status='block_hold'",
                    (cash.hold(row["instance_id"], ver),),
                )
        with cash.db() as db:
            responses[role]["nanoyuan"] = db.execute(
                "select sum(amount) from calls where method=? and status='settled'", (meter.label,)
            ).fetchone()[0]
        save(ART / "api-receipts.json", responses)
    print(responses)


if __name__ == "__main__":
    run(sys.argv[1:] == ["api"])
