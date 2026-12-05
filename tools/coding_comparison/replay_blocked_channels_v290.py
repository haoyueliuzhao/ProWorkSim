"""Development replay of native channel receipts after opening the v290 blind labels."""

import sys
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from organization_learning_v280 import read, save


def blocked_channels(packet):
    """A pending message and a matching work blocker must identify the same obligation."""
    project = packet["project"]
    message = project.get("triggering_channel_message") or {}
    if message.get("delivered") is not False:
        return []
    org = packet["organization"]
    records = []
    for request in project.get("channel_requests", []):
        key = request.get("id")
        sender, recipient = request.get("sender"), request.get("recipient")
        if (
            not key
            or key != message.get("request")
            or request.get("status") != "pending"
            or request.get("tool") != "send_message"
            or sender == recipient
            or (sender, recipient) != (message.get("sender"), message.get("recipient"))
            or any(org["members"].get(member) != "live" for member in (sender, recipient))
        ):
            continue
        for work in sorted(set(request.get("tasks", [])) & set(message.get("tasks", []))):
            obligation = packet["obligations"].get(work, {})
            assignment = org["work"].get(work, {})
            product = project.get("work_product_states", {}).get(work, {})
            if (
                not obligation
                or assignment.get("completed") is not False
                or product.get("state") != "BLOCKED"
            ):
                continue
            if any(
                b.get("request") == key and b.get("reason") == "ungranted_channel"
                for b in product.get("open_blockers", [])
            ):
                records.append(
                    dict(
                        request=key,
                        sender=sender,
                        recipient=recipient,
                        work=work,
                        owner=assignment["owner"],
                    )
                )
    return records


def run():
    root = Path(__file__).resolve().parents[2] / "artifacts/osa-pattern-index-v287/v290/native"
    labels = read(root / "results.json")
    rows = []
    for row in labels["rows"]:
        packet = read(root / "blind-inputs" / (row["site"] + ".json"))
        hits = blocked_channels(packet)
        if hits:
            for modification in ("delivered", "different_receipt", "missing_blocker", "completed"):
                control = deepcopy(packet)
                message = control["project"]["triggering_channel_message"]
                if modification == "delivered":
                    message["delivered"] = True
                elif modification == "different_receipt":
                    message["request"] = "different_control_id"
                else:
                    for hit in hits:
                        if modification == "missing_blocker":
                            control["project"]["work_product_states"][hit["work"]][
                                "open_blockers"
                            ] = []
                        else:
                            control["organization"]["work"][hit["work"]]["completed"] = True
                if blocked_channels(control):
                    raise ValueError("Failed counterexample " + modification)
        rows.append(
            dict(
                site=row["site"],
                hits=hits,
                both_organization=all(
                    row[k]["verdict"] == "CONFIRMED" and row[k]["category"] == "organization"
                    for k in ("primary", "independent")
                ),
                both_normal=all(row[k]["verdict"] == "NORMAL" for k in ("primary", "independent")),
            )
        )
    save(
        root / "channel-replay-development.json",
        dict(
            sites=len(rows),
            flagged=sum(bool(r["hits"]) for r in rows),
            recognized=sum(bool(r["hits"]) and r["both_organization"] for r in rows),
            reference_organization=sum(r["both_organization"] for r in rows),
            flagged_on_normal=sum(bool(r["hits"]) and r["both_normal"] for r in rows),
            reference_normal=sum(r["both_normal"] for r in rows),
            synthetic_negative_checks=4 * sum(bool(r["hits"]) for r in rows),
            rows=rows,
            activated=0,
            scope="Developed on opened labels. Identifies a documented blocked exchange only; its importance, whether another channel carried the product and whether reorganization is worthwhile require separate evidence.",
        ),
    )


if __name__ == "__main__":
    run()
