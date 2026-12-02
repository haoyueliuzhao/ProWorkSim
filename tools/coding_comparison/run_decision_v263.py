"""Independently review real public states, then assess one OSA choice per admitted site."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json, sys, fcntl
from decimal import Decimal

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import screen_organization_v263 as screen
import run_workflow_v261 as harness
from proworksim import software_osa_decision_v263 as policy
from proworksim import software_organization_patch_v262 as contract
from proworksim.software_fixed_organization_clone_v131 import clone_function

ROOT, ART, OUT, read, save = screen.ROOT, screen.ART, screen.OUT, screen.read, screen.save
V = "osa-decision-v263"
CAP = 1137888730520
LIMIT = 140000
CHECK = "Independently assess this public predecision state before any strategist selection. Does specific evidence indicate work another worker can perform, or a justified normal KEEP control? Verify actual source, actionable permissions, possible differences in actions and enough shared resources for execution, validation and delivery. Never infer blockage from a dependency edge alone or failure from a generic passing or missing test. Return eligible, normal_control, or insufficient, concrete evidence keys, possible alternative IDs, and your reason. You do not see suffixes, official scores or the strategist's reply."


def reviewer(state):
    spec = policy.obj(
        dict(
            verdict={"enum": ["eligible", "normal_control", "insufficient"]},
            evidence={
                "type": "array",
                "minItems": 1,
                "items": {"enum": list(state["project_graph"])},
            },
            alternatives={
                "type": "array",
                "items": {"enum": ["KEEP", *state["candidates"]]},
                "uniqueItems": True,
            },
            reason=policy.TEXT,
        )
    )
    return policy.request(CHECK, policy.packet(state), spec)


class MeteredCalls:
    def __init__(self, task, index, version, limit, where):
        self.task = task
        self.version = version
        self.limit = limit
        self.where = where
        self.meter = harness.cash.Meter(
            {"instance_id": task, "index": index}, "decision", limit, version=version, cap=CAP
        )
        M = harness.base.repair.first.M
        mf = ROOT / "runs/software-benchmark-v055/tokenizer-r1/manifest.json"
        counter = M.OfficialDeepSeekCounter(
            mf, manifest_sha256=harness.sha256(mf.read_bytes()).hexdigest()
        )
        self.backend = M.Backend(
            where / "api",
            self.meter,
            self.meter.slot,
            counter,
            M.DirectHTTPS(M.load_api_key(ROOT / ".env"), timeout_seconds=180),
            {"activate_organization"},
        )
        self.spent = 0

    def ask(self, req, phase):
        body = self.backend.post(
            "/chat/completions",
            dict(
                team_slot_id=self.meter.slot,
                request_id=self.meter.slot + ":" + phase,
                member_id="member_001",
                usage_id="agent",
                wire=req,
            ),
        )
        usage = body["usage"]
        self.spent += usage["total_tokens"]
        save(
            self.where / (phase + ".json"),
            dict(phase=phase, request_hash=screen.digest(req), usage=usage),
        )
        return body

    def release(self):
        with harness.cash.db() as db:
            db.execute(
                "update calls set status='released',amount=0 where id=? and status='block_hold'",
                (harness.cash.hold(self.task, self.version),),
            )


def run_one(pack):
    task = pack["task"]
    path = OUT / "calls" / task
    s = read(ROOT / pack["packet"])
    assert screen.digest(s) == pack["packet_digest"]
    reservation = clone_function(harness.cash.admit_block, {**vars(harness.cash), "LIMIT": LIMIT})
    if not reservation(task, arms=1, version=V, cap=CAP):
        return dict(task=task, status="budget_not_admitted")
    api = None
    result = dict(task=task, source=pack["source"], stratum=pack["trigger"]["type"])
    try:
        api = MeteredCalls(task, pack["task_index"], V, LIMIT, path)
        req = reviewer(s)
        review = policy.parse(api.ask(req, "independent_review"))
        from jsonschema import Draft202012Validator

        Draft202012Validator(req["tools"][0]["function"]["parameters"]).validate(review)
        result["independent_review"] = review
        if review["verdict"] == "insufficient" or (
            review["verdict"] == "eligible" and not review["alternatives"]
        ):
            result.update(status="not_admitted")
        else:
            choice, trace = policy.assess(s, api.ask)
            proposal = policy.compile_choice(s, choice)
            result.update(
                status="decision_checked",
                choice=choice,
                phases=[x["phase"] for x in trace],
                proposal=proposal,
                source_of_decision="controller_abstention"
                if trace[-1]["phase"] == "controller_abstention"
                else "model",
                activation="not_executed_in_archived_decision",
                worker_product=None,
            )
            save(path / "decision-trace.json", trace)
    except Exception as exc:
        result.update(status="technical_unknown", error=type(exc).__name__ + ": " + str(exc)[:450])
    finally:
        if api:
            api.release()
            result["tokens"] = api.spent
        else:
            with harness.cash.db() as db:
                db.execute(
                    "update calls set status='released',amount=0 where id=? and status='block_hold'",
                    (harness.cash.hold(task, V),),
                )
    save(ART / "cases" / (task + ".json"), result)
    return result


def main():
    p = ART / "protocol.json"
    if sys.argv[1:] == ["freeze"]:
        if p.exists():
            raise ValueError("Already frozen")
        gate = {
            k: read(ROOT / "artifacts/osa-contract-v262" / (k + ".json"))
            for k in ("third-member", "dependency", "final-integration")
        }
        if not all(v["passed"] for v in gate.values()):
            raise ValueError("SDK admission incomplete")
        s = read(ART / "screen.json")
        save(
            p,
            dict(
                version=V,
                cap_nanoyuan=CAP,
                authorized_existing_balance_cny="205.91195560",
                state_token_ceiling=LIMIT,
                maximum_calls_per_state=4,
                rules="Separate stateless same-model eligibility review before strategist selection. Rule check, CHANGE critic, at most one targeted repair, final check. Rejected sites and unresolved findings retained. No suffix scores.",
                cases=[{**r, "task_index": i} for i, r in enumerate(s["selected"])],
                sdk_controls=list(gate),
                code={
                    str(f.relative_to(ROOT)): harness.sha256(f.read_bytes()).hexdigest()
                    for f in (
                        Path(__file__),
                        Path(screen.__file__),
                        Path(policy.__file__),
                        Path(contract.__file__),
                    )
                },
            ),
        )
        return
    config = read(p)
    fs = config["code"]
    assert all(harness.sha256((ROOT / f).read_bytes()).hexdigest() == h for f, h in fs.items())
    with (OUT / "dispatch.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if (ART / "cases").exists():
            raise ValueError("Batch already used")
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(run_one, config["cases"]))
    with harness.cash.db() as db:
        ledger = db.execute(
            "select status,count(*),sum(tokens),sum(amount) from calls where method like ? group by status",
            (V + "/%",),
        ).fetchall()
    save(ART / "results.json", dict(results=results, ledger=ledger))
    print([(r["task"], r["status"], r.get("choice", {}).get("choice")) for r in results], ledger)


if __name__ == "__main__":
    main()
