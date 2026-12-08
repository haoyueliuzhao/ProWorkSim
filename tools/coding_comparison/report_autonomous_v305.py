"""Count decision sites, keeping opportunities and causal outcomes distinct from offered actions."""

import json
from pathlib import Path
from report_v303 import summarize, ROOT
from report_lifecycle_v301 import read, process

V = "osa-autonomous-v305"
GEN = ROOT / "runs/coding-baselines-25-20261130/generation" / V
DIMS = [f"D{i}" for i in range(8)]


def matrix(ep):
    traced = {r["at"]: r for r in process(ep)} if (ep / "result.json").exists() else {}
    events = []
    for path in sorted((ep / "decisions").glob("*/decision.json")):
        st = read(path.parent / "state.json")
        decision = read(path)
        proposal = read(path.parent / "proposal.json")
        available = {
            op["dimension"]
            for c in st.get("candidates", {}).values()
            for op in c.get("operations", [])
        }
        chosen = st.get("candidates", {}).get(proposal.get("choice"), {}).get("operations", [])
        selected = {x["dimension"] for x in chosen}
        active = (
            selected
            if decision["status"] == "CHANGE"
            and decision.get("version_before") != decision.get("version_after")
            else set()
        )
        detail = traced.get(decision["opportunity"], {})
        for dim in DIMS:
            # A later producer turn is mechanically verifiable for a TURN to that producer.
            realized = None
            if (
                dim == "D7"
                and dim in active
                and any(
                    op.get("operation") == "TURN" and op.get("member") == detail.get("producer")
                    for op in chosen
                )
            ):
                realized = (
                    bool(detail.get("producer_next_opportunity"))
                    if ep.joinpath("result.json").exists()
                    else None
                )
            events.append(
                dict(
                    at=decision["opportunity"],
                    dimension=dim,
                    opportunity=None,
                    available=dim in available,
                    selected=dim in selected,
                    activated=dim in active,
                    realized=realized,
                    outcome=None,
                    decision=decision["status"],
                    trace=str(path.relative_to(ROOT)),
                    operations=[x for x in chosen if x["dimension"] == dim],
                    product_receipts={
                        k: detail.get(k)
                        for k in (
                            "native_products",
                            "peer_receipt_evidence",
                            "adoption_receipts",
                            "findings",
                        )
                        if detail.get(k)
                    }
                    if dim in active
                    else {},
                )
            )
    return events


def report():
    result = summarize(V, "no-history organization development panel")
    slots = {(r["task"], r["arm"]): r for r in result["rows"]}
    result["environment_revisions"] = {}
    for revision in sorted((ROOT / "artifacts").glob(V + "-fb-r*")):
        more = summarize(revision.name, "FeatureBench environment revision")
        result["environment_revisions"][revision.name] = more["queue"]
        for row in more["rows"]:
            slots[row["task"], row["arm"]] = row
    result["rows"] = list(slots.values())
    for r in result["rows"]:
        ep = ROOT / r["source"] / "episode"
        if r["arm"] != "F0":
            continue
        decisions = matrix(ep)
        r["dimensions"] = decisions
        r["dimension_site_counts"] = {
            d: {
                k: sum(x[k] is True for x in decisions if x["dimension"] == d)
                for k in ("available", "selected", "activated", "realized")
            }
            for d in DIMS
        }
        r["opening"] = read(ep.parent / "opening.json").get("status")
    return result


if __name__ == "__main__":
    print(json.dumps(report(), ensure_ascii=False, indent=2))
