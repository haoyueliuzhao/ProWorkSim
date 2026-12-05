"""Issue actual strategy selections only if the pre-registered incremental retrieval gate passed."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evaluate_pattern_retrieval_v288 as trial
from organization_learning_v280 import read, save, digest, identity
from proworksim import software_organization_pattern_index as idx
from jsonschema import Draft202012Validator


def run():
    root = trial.DEST
    result = read(root / "results.json")
    plan = read(trial.intake.PLAN)
    if not result["gate"]:
        save(
            root / "decision-admission.json",
            dict(
                admitted=False,
                physical_decisions=0,
                official_scores=0,
                source=digest(root / "results.json"),
                reason="Frozen incremental retrieval criterion not met.",
            ),
        )
        return

    def one(task):
        row, arm = task
        i = str(row["index"])
        pred = read(root / "predictions" / (i + ".json"))
        s = read(root / "states" / (i + ".json"))
        site = pred["site"]
        out = root / "osa-decisions" / arm / (site + ".json")
        if out.exists():
            return read(out)
        material = read(root / "blind-inputs" / (site + ".json"))["public_state"]
        wire = trial.wire_options(material, pred["arms"][arm]["cards"])
        if identity(wire) != pred["arms"][arm]["request_sha256"]:
            raise ValueError("Different policy input")
        meter = trial.prev.native.DecisionClient(
            trial.intake.RUN / "strategy" / arm / site,
            dict(index=site, instance_id=row["instance_id"]),
            "v288-adjudicated-" + arm,
            100000,
            plan["spending_ceiling"],
        )
        rec = dict(
            task=row["instance_id"],
            arm=arm,
            site=site,
            wire=identity(wire),
            status="technical_unknown",
            applied=False,
        )
        try:
            body = meter.ask(wire, "select")
            ct = body["choices"][0]
            m = ct["message"]
            tc = m.get("tool_calls") or []
            rec["status"] = "invalid"
            rec["usage"] = body["usage"]
            if len(tc) == 1 and tc[0]["function"]["name"] == "select_organization":
                proposal = json.loads(tc[0]["function"]["arguments"])
            elif not tc and ct.get("finish_reason") == "stop":
                proposal = json.loads(m.get("content") or "")
            else:
                raise ValueError("No unique model decision")
            Draft202012Validator(wire["tools"][0]["function"]["parameters"]).validate(proposal)
            choice = proposal["choice"]
            rec.update(
                status="valid",
                proposal=proposal,
                legal_ops=idx.bind(s, choice)["operations"] if choice != "ABSTAIN" else [],
            )
        except Exception as exc:
            rec["detail"] = str(exc)[:280]
        save(out, rec)
        return rec

    with ThreadPoolExecutor(8) as pool:
        records = list(pool.map(one, [(r, a) for r in plan["rows"] for a in trial.ARMS]))
    save(
        root / "decision-admission.json",
        dict(
            admitted=True,
            slots=len(records),
            dispositions=Counter(x["status"] for x in records),
            official_scores=0,
            source=digest(root / "results.json"),
        ),
    )


if __name__ == "__main__":
    run()
