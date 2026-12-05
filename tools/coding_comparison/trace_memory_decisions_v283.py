"""Replay paid decisions and locate the first broken link without rerunning the model."""

from collections import Counter, defaultdict
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_organization_memory_v283 as study
from organization_learning_v280 import GEN, ROOT, identity, read, save


def retrieval_trace(state, records):
    context = study.eng.memory.context("response", state)
    facts = {(a, v) for a, values in context.items() for v in values}
    menu = [{o["operation"] for o in c["operations"]} for c in state["candidates"].values()]
    reasons = {}
    for rid, rec in records.items():
        if rec["kind"] != "ResponseExperience" or not rec.get("active"):
            continue
        ops = set(rec["intervention"]["operations"]) - {"KEEP"}
        if ops and not any(ops <= m for m in menu):
            why = "operations_unavailable"
        elif any((v["axis"], v["fact"]) not in facts for v in rec["required"]):
            why = "required_context_missing"
        elif any((v["axis"], v["fact"]) in facts for v in rec["excluded"]):
            why = "counterexample_excludes"
        elif not any(set(w["anomaly"]) & set(context["anomaly"]) for w in rec["contexts"]):
            why = "no_matching_observed_anomaly"
        else:
            why = "eligible_before_ranking"
        reasons[rid] = why
    return dict(
        observable_anomalies=context["anomaly"],
        reason_by_card=reasons,
        offered=[v["id"] for v in study.eng.memory.retrieve(records, "response", state)],
    )


def run():
    plan = read(study.OUT / "protocol.json")
    lib = study.eng.memory.load(study.eng.LIBRARY, plan["library"])
    items = []
    triggers = []
    groups = defaultdict(Counter)
    for row in plan["rows"]:
        if row["stage"] != "response":
            continue
        state = read(ROOT / row["input"])
        source = identity([study.SALT, "response", row["task"]])[:16]
        triggers.append(dict(task=row["task"], **retrieval_trace(state, lib)))
        for arm in study.ARMS:
            record = read(study.OUT / "decisions" / arm / (source + ".json"))
            folder = GEN / "v283" / arm / source
            engine = (
                study.old.managed.policy if "execution_access" in state else study.old.historical
            )

            def replay(wire, phase):
                files = list((folder / phase / "api").glob("*/response.json"))
                if len(files) != 1:
                    raise ValueError("Missing exact stored phase")
                submitted = read(files[0].with_name("request.json"))["payload"]["wire"]
                if identity(submitted) != identity(study.old.add_memories(wire, record["cards"])):
                    raise ValueError("Policy replay request differs from original")
                return read(files[0])

            result, trace = engine.assess(state, replay)
            if result != record["proposal"]:
                raise ValueError("Replay changed model decision")
            evidence = []
            for ph in trace:
                evidence.append(
                    {
                        k: v
                        for k, v in ph.items()
                        if k
                        in (
                            "phase",
                            "status",
                            "error",
                            "errors",
                            "findings",
                            "reason",
                            "field",
                            "critique",
                            "issues",
                            "critic_findings",
                        )
                    }
                )
            repair = list((folder / "targeted_repair" / "api").glob("*/request.json"))
            if repair:
                findings = (
                    json.loads(read(repair[0])["payload"]["wire"]["messages"][-1]["content"]).get(
                        "findings"
                    )
                    or []
                )
                issues = sorted(
                    {q["field"] for q in findings if isinstance(q, dict) and q.get("field")}
                )
            else:
                findings = []
                issues = []
            fallback = record["status"] == "controller_fallback"
            groups[arm].update(decisions=1, fallback=fallback, cards_shown=bool(record["cards"]))
            if fallback:
                for field in issues:
                    groups[arm]["first_repair_field_" + field] += 1
            items.append(
                dict(
                    task=row["task"],
                    arm=arm,
                    status=record["status"],
                    field_failures=issues,
                    prior_repair_findings=findings,
                    phases=evidence,
                )
            )
    save(
        study.OUT / "native-diagnostics.json",
        dict(
            physical_calls=0,
            replayed=len(items),
            by_arm=groups,
            retrieval=triggers,
            decisions=items,
        ),
    )


if __name__ == "__main__":
    run()
