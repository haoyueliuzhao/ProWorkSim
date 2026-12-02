"""Independent single-turn audit of the published final decisions, blinded to actions and grades."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
from jsonschema import Draft202012Validator

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import run_decision_v263 as b

V = "osa-decision-v263-adjudication"
ART = b.ART / "decision-review"
OUT = b.OUT / "decision-review"
LIMIT = 25000
PROMPT = """Assess a proposed organization decision independently using just the given public evidence. You do not see the study arm, executed actions or eventual repair outcome. Decide whether its engineering assessment is supported, whether the proposed action (including KEEP or ABSTAIN) is justified, whether the next step is feasible, and whether a CHANGE would add distinct actionable information or work relative to KEEP. Uncertainty is allowed. Do not award credit for completing a form, or infer a problem from absent data. Explain a concrete deciding fact. Return one assessment."""


def build(state, d):
    spec = b.policy.obj(
        dict(
            engineering_assessment={"enum": ["supported", "unsupported", "uncertain"]},
            chosen_action={"enum": ["justified", "unjustified", "uncertain"]},
            first_step={"enum": ["feasible", "infeasible", "uncertain"]},
            incremental_value={"enum": ["demonstrable", "absent", "uncertain", "not_applicable"]},
            reason=b.policy.TEXT,
        )
    )
    return b.policy.request(
        PROMPT, {"public_state": b.policy.packet(state), "proposed_decision": d}, spec
    )


def main():
    ART.mkdir(parents=True, exist_ok=True)
    first = b.read(b.ART / "receipt-r2/protocol.json")
    cases = {
        r["task"]: r
        for r in b.read(b.ART / "receipt-r2/results.json")["results"]
        if r["status"] == "decision_checked"
    }
    plan = ART / "protocol.json"
    if sys.argv[1:] == ["freeze"]:
        assert not plan.exists()
        included = []
        for c in first["cases"]:
            if c["task"] in cases:
                w = build(b.read(b.ROOT / c["packet"]), cases[c["task"]]["choice"])
                included.append(
                    {"id": c["task"], "packet": c["packet"], "input_sha": b.screen.digest(w)}
                )
        b.save(
            plan,
            dict(
                cases=included,
                cap=b.CAP,
                token_ceiling_each=LIMIT,
                protocol="All final v263 decisions including controller abstentions. Same-family independent grading, no hidden tests, no downstream publications, no filtering by outcomes.",
            ),
        )
        return

    def one(c):
        t = c["id"]
        req = build(b.read(b.ROOT / c["packet"]), cases[t]["choice"])
        assert b.screen.digest(req) == c["input_sha"]
        reserve = b.clone_function(
            b.harness.cash.admit_block, {**vars(b.harness.cash), "LIMIT": LIMIT}
        )
        if not reserve(t, arms=1, version=V, cap=b.CAP):
            return {"task": t, "status": "not_admitted"}
        meter = None
        try:
            meter = b.MeteredCalls(t, 0, V, LIMIT, OUT / t)
            raw = b.policy.parse(meter.ask(req, "blind_review"))
            Draft202012Validator(req["tools"][0]["function"]["parameters"]).validate(raw)
            return {"task": t, "status": "reviewed", "assessment": raw, "tokens": meter.spent}
        except Exception as exc:
            return {"task": t, "status": "technical_unknown", "error": str(exc)[:300]}
        finally:
            if meter:
                meter.release()
            else:
                with b.harness.cash.db() as db:
                    db.execute(
                        "update calls set status='released',amount=0 where id=? and status='block_hold'",
                        (b.harness.cash.hold(t, V),),
                    )

    with ThreadPoolExecutor(3) as pool:
        results = list(pool.map(one, b.read(plan)["cases"]))
    b.save(ART / "outcomes.json", results)
    print([(r["task"], r.get("assessment", {}).get("chosen_action")) for r in results])


if __name__ == "__main__":
    main()
