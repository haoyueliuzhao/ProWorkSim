"""Independent, outcome-blind reference labels. The detector has no access to holdout labels."""

from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from adaptation_campaign import ART, ROOT, digest, identity, jobs, obj, paid, read, save
from freeze_adaptation_windows import HIST, RUNDIR

DEST = ART / "blind-review"
BASE = """You are an independent reviewer of anonymized historical coding-team windows. Report only what was visible by the last action. eN is an original action index within this window's run. A missing result, an unseen peer artifact, ordinary exploration, a single failed test or repeated reads alone do not prove a breakdown. A refusal may show a real problem when the scope and attempt are identifiable. Confirm only supported, consequential problems. Distinguish an engineering defect from a coordination problem and distinguish the need for intervention from whether an exact recorded menu actually offers it. Missing menus or outcomes remain unknown. Known seed meanings: A1 sustained repair failures on an identified target, A2 missing prerequisite, A3 integration conflict, A4 unverified identified product, A5 persistently stalled delivery. OUTSIDE is allowed for a directly supported different mechanism. NORMAL means no observed breakdown in this window. UNKNOWN is legitimate. Use only the given per-window event identifiers. All fields refer to this window only."""
PROMPTS = {
    "reader-A": BASE
    + " First reconstruct the chronology and identify the strongest factual claim. Test an alternative explanation before recording your verdict.",
    "reader-B": BASE
    + " First identify the applicable obligation and owner, then check the receipts. Independently decide if any alternative organization change has a factual basis.",
    "adjudicator": BASE
    + " Two anonymized prior opinions disagree. Independently verify them against the original events. Keep UNKNOWN whenever the disagreement cannot be resolved from these facts.",
}


def enum(*v):
    return dict(type="string", enum=list(v))


LABEL = obj(
    dict(
        id={"type": "string"},
        finding=enum("CONFIRMED", "NORMAL", "UNKNOWN"),
        scope={"type": "string"},
        layer=enum("engineering", "organization", "both", "none", "unknown"),
        owner_can_handle=enum("yes", "no", "unknown"),
        intervention_warranted=enum("yes", "no", "unknown"),
        seed=enum("A1", "A2", "A3", "A4", "A5", "OUTSIDE", "NONE", "UNKNOWN"),
        evidence_ids=dict(type="array", items={"type": "string"}, uniqueItems=True),
        reason={"type": "string"},
    )
)
SCHEMA = obj({"labels": dict(type="array", items=LABEL)})
AXES = ("finding", "layer", "owner_can_handle", "intervention_warranted", "seed")


def reference():
    i = read(HIST / "index.json")
    packets = read(ROOT / i["packets"])
    if digest(ROOT / i["packets"]) != i["packets_sha256"]:
        raise ValueError("Window archive changed")
    return i, packets


def freeze_review():
    index, _ = reference()
    f = DEST / "protocol.json"
    if f.exists():
        return read(f)
    plan = dict(
        index_sha256=digest(HIST / "index.json"),
        prompt_digests={k: identity(v) for k, v in PROMPTS.items()},
        schema=identity(SCHEMA),
        ordering="Independent deterministic ordering by opaque window ID per reader. No task, repository, split, proposal, future action, other review or terminal score in either reader input.",
        reviewers="two independently sampled DeepSeek Flash non-thinking contexts, not human panelists",
        batch=4,
        resolution="Agreement across finding, layer, owner capability, intervention warrant and seed stands. Adjudicate any disagreement or missing review; mark inadequate receipts or errors UNKNOWN and retain missingness. No vote is ground truth outside this operational reference.",
    )
    save(f, plan)
    return plan


def validate(row, packet):
    ids = {x["id"] for x in packet["events"]}
    if not set(row["evidence_ids"]) <= ids:
        return False
    if row["finding"] == "CONFIRMED":
        return (
            bool(row["evidence_ids"])
            and row["layer"] in {"engineering", "organization", "both"}
            and row["seed"] not in {"NONE"}
        )
    return row["finding"] != "NORMAL" or row["seed"] == "NONE"


def label_batches(role, packets, ids, opinions=None):
    ids = sorted(ids, key=lambda k: identity([role, k]))
    groups = [ids[i : i + 4] for i in range(0, len(ids), 4)]

    def one(group):
        src = []
        for k in group:
            data = {"window": packets[k]}
            if opinions is not None:
                data["prior_views"] = opinions[k]
            src.append(data)
        batch = identity([role, group])[:20]
        result = paid(role, batch, PROMPTS[role], {"windows": src}, SCHEMA, output=3600)
        items = result.get("answer", {}).get("labels", [])
        counts = Counter(r["id"] for r in items)
        return {
            row["id"]: row
            for row in items
            if row["id"] in group and counts[row["id"]] == 1 and validate(row, packets[row["id"]])
        }

    all_rows = jobs(groups, one, workers=8)
    return {k: v for rows in all_rows for k, v in rows.items() if k in packets}


def run():
    idx, packets = reference()
    plan = freeze_review()
    if plan["prompt_digests"] != {k: identity(v) for k, v in PROMPTS.items()} or plan[
        "schema"
    ] != identity(SCHEMA):
        raise ValueError("Frozen reference rubric changed")

    def reader(role):
        out = label_batches(role, packets, list(packets))
        save(RUNDIR / (role + ".json"), out)
        return out

    a, b = jobs(["reader-A", "reader-B"], reader, workers=2)
    agree = {k for k in packets if k in a and k in b and all(a[k][s] == b[k][s] for s in AXES)}
    pending = {k: [v[k] for v in (a, b) if k in v] for k in packets if k not in agree}
    third = label_batches("adjudicator", packets, list(pending), pending)
    for part in ("discovery", "revision", "holdout"):
        subset = [x["id"] for x in idx["windows"] if x["split"] == part]
        rows = {}
        for k in subset:
            if k in agree:
                chosen = dict(
                    a[k], evidence_ids=sorted(set(a[k]["evidence_ids"] + b[k]["evidence_ids"]))
                )
            else:
                chosen = third.get(
                    k,
                    dict(
                        id=k,
                        finding="UNKNOWN",
                        scope="unknown",
                        layer="unknown",
                        owner_can_handle="unknown",
                        intervention_warranted="unknown",
                        seed="UNKNOWN",
                        evidence_ids=[],
                        reason="insufficient reviewed evidence",
                    ),
                )
            rows[k] = dict(
                label=chosen,
                provenance="two_reader_agreement"
                if k in agree
                else "adjudicated"
                if k in third
                else "unavailable",
                first=a.get(k),
                second=b.get(k),
                third=third.get(k),
            )
        save(DEST / (part + ".json"), rows)
    common = set(a) & set(b)
    save(
        DEST / "receipt.json",
        dict(
            windows=len(packets),
            reader_A=len(a),
            reader_B=len(b),
            paired=len(common),
            both_finding_agreement=sum(a[k]["finding"] == b[k]["finding"] for k in common),
            all_axes_agreement=len(agree),
            referred=len(pending),
            adjudicated=len(third),
            incomplete=len(pending) - len(third),
        ),
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["freeze"]:
        freeze_review()
    else:
        run()
