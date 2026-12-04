"""Evaluate the cross-tool repair on the same separately frozen, outcome-blind panel."""

from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import verify_coordination_observer as experiment
from adaptation_campaign import ROOT, digest, read, rel, save
from proworksim.software_fixed_organization_clone_v131 import clone_function

OUT = experiment.ART / "r2"


def freeze():
    file = OUT / "protocol.json"
    if file.exists():
        p = read(file)
    else:
        base = read(experiment.PLAN)
        source = ROOT / "src/proworksim/software_coordination_observer.py"
        p = dict(
            base,
            implementation={
                **base["implementation"],
                rel(source): digest(source),
                rel(__file__): digest(__file__),
            },
            revised_from=rel(experiment.PLAN),
            frozen_at=datetime.now(timezone.utc).isoformat(),
            reference_existed_at_freeze=(experiment.ART / "blind-reference.json").exists(),
            previous_predictions=digest(experiment.ART / "predictions.json"),
            change="A refused reviewer assignment and a refused direct message require identical work, delegating actor and intended reviewer. A real grant, delivery, work completion or graph replacement separates episodes. Trigger a review opportunity only. Identified on one of the old, previously inspected Django windows. Fresh predictions remain unseen by the reference readers.",
        )
        save(file, p)
    capture = clone_function(experiment.capture, {**vars(experiment), "ART": OUT})
    capture(p)
    new_packets = OUT / "blind-packets.json"
    if digest(new_packets) != digest(experiment.ART / "blind-packets.json"):
        raise ValueError("Changed the material used by the independent reference")
    return p


def evaluate():
    p = freeze()
    experiment.evaluate()
    r1 = read(experiment.ART / "evaluation.json")
    old = read(experiment.ART / "predictions.json")
    predictions = read(OUT / "predictions.json")
    truth = read(experiment.ART / "blind-reference.json")
    if truth["predictions_frozen"] != p["previous_predictions"]:
        raise ValueError("Wrong reference or frozen comparator")
    labels = {k: v["label"] for k, v in truth["rows"].items()}
    for part in experiment.PARTS:
        labels.update(
            {
                k: v["label"]
                for k, v in read(experiment.OLD / f"blind-review/final/{part}.json").items()
            }
        )
    groups = {}
    per_window = []
    for item in p["historical"] + p["fresh"]:
        k = item["id"]
        label = labels[k]
        truth_status = label["finding"]
        part = item["split"]
        c = groups.setdefault(part, Counter())
        c["windows"] += 1
        c[truth_status] += 1
        hits = predictions[k]["alerts"]

        def matches(hit):
            return truth_status == "CONFIRMED" and bool(
                set(label["evidence_ids"]) & set(hit["observed"])
            )

        linked = [h for h in hits if matches(h)]
        for field, prior in (
            ("original", old[k]["previous"]),
            ("codes_only", old[k]["decoded_only"]),
            ("r1", old[k]["alerts"]),
            ("r2", hits),
        ):
            c[field + "_detected"] += any(matches(h) for h in prior)
            c[field + "_flagged"] += bool(prior)
            c[field + "_normal"] += bool(prior) and truth_status == "NORMAL"
            c[field + "_unknown"] += bool(prior) and truth_status == "UNKNOWN"
            c[field + "_unlinked_positive"] += (
                bool(prior) and truth_status == "CONFIRMED" and not any(matches(h) for h in prior)
            )
        c["alerts"] += len(hits)
        c["linked_alerts"] += len(linked)
        c["unknown_alerts"] += len(hits) if truth_status == "UNKNOWN" else 0
        c["normal_alerts"] += len(hits) if truth_status == "NORMAL" else 0
        c["recovered_while_observed"] += sum(
            e["status"] == "recovered" for e in predictions[k]["transitions"]
        )
        for m in predictions[k]["projections"]:
            c["refusals"] += 1
            c["recovered_codes"] += m["before"] != m["after"]
            c["unclassified_exception"] += m["after"] == "unclassified_exception"
        per_window.append(
            dict(
                id=k,
                split=part,
                task=item["task"],
                finding=truth_status,
                reference=label["evidence_ids"],
                reason=label["reason"],
                linked=[h["id"] for h in linked],
                alerts=[h["id"] for h in hits],
            )
        )
    pairs = list(truth["rows"].values())
    agree = sum(
        r["first"]["finding"] == r["second"]["finding"] for r in pairs if r["first"] and r["second"]
    )
    save(
        OUT / "evaluation.json",
        dict(
            splits=groups,
            rows=per_window,
            reference=rel(experiment.ART / "blind-reference.json"),
            votes=dict(
                first=sum(bool(r["first"]) for r in pairs),
                second=sum(bool(r["second"]) for r in pairs),
                both=sum(bool(r["first"] and r["second"]) for r in pairs),
                findings_agree=agree,
                adjudicated=sum(r["provenance"] == "adjudicated" for r in pairs),
                unresolved=sum(r["provenance"] == "unavailable" for r in pairs),
            ),
            fresh_tasks=r1["fresh_tasks"],
            fresh_repositories=r1["fresh_repositories"],
            actual_cost=r1["billing"],
            account=r1["account"],
            original_result_unchanged=r1["historical_result_unchanged"],
        ),
    )


if __name__ == "__main__":
    {"freeze": freeze, "evaluate": evaluate}[sys.argv[1]]()
