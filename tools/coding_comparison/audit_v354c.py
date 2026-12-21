"""Compare the initial actual model wire to the archived v354b first call."""

from pathlib import Path
from collections import Counter
import json
from audit_v354a import calls, read, digest

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "artifacts/local-v354c"
WORK = ROOT / "runs/local-v354c"


def roster(folder):
    rows = []
    for path in folder.glob("start/calls/OSA/*/request.json"):
        wire = read(path)
        if wire["tools"][0]["function"]["name"] != "SELECT_TEAM":
            continue
        user = json.loads(wire["messages"][1]["content"])
        if "correction" in user:
            continue
        order = wire["tools"][0]["function"]["parameters"]["properties"]["team"]["items"][
            "properties"
        ]["member"]["enum"]
        shown = "".join(order)
        order.sort()
        rows.append((shown, digest(wire)))
    (row,) = rows
    return row


def audit():
    plan = read(OUT / "protocol.json")
    prior = {x["task"]: x for x in read(OUT.parent / "local-v354b/audit.json")["cases"]}
    result = []
    totals = Counter()
    for iid, order in plan["orders"].items():
        d = WORK / "generation/opening" / iid
        a = read(d / "result.json")
        first, sha = roster(d)
        ref, control = roster(ROOT / "runs/local-v354b/generation/opening" / iid)
        assert first == order and ref == "ABCD" and control == sha
        records = calls(d)
        assert set(records) == {x["request"] for x in a["opening_calls"]}
        assert sum(q["tokens"] for q in records.values()) == a["opening_tokens"]
        good = not a["fallback"]
        lead = a["graph"]["integrator"] if good else None
        totals.update(
            requests=len(records),
            tokens=a["opening_tokens"],
            accepted=good,
            first_pass=good and len(records) == 2,
            first_id=lead == order[0],
            owner_A=lead == "A",
            four_members=good and a["members"] == 4,
            changed_size=good and a["members"] != prior[iid]["members"],
        )
        result.append(
            dict(
                task=iid,
                order=order,
                first_request_hash_after_sort=sha,
                owner=lead,
                old_members=prior[iid]["members"],
                effective_members=a["members"],
                fallback=a["fallback"],
                graph=a["graph"],
                calls=a["opening_calls"],
                tokens=a["opening_tokens"],
            )
        )
    c = read(WORK / "generation/resolution/prior-conflict/result.json")
    if c.get("choice") == "SET_SCHEDULE":
        assert c["order"] == ["B"] and c["focus"] == [43, 60]
    assert c["status"] in ("retained", "withdrawn")
    assert len(result) == 12
    return dict(orders=totals, rows=result, conflict=c)


if __name__ == "__main__":
    out = audit()
    print(out["orders"], out["conflict"])
    (OUT / "audit.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n")
