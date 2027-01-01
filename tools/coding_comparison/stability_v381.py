"""Pairing audit; no generation or independent-outcome claims."""

from inputs_v381 import ART, read, fixed, digest, r
import json
from collections import Counter


def main():
    root = r.DATA / "runs/local-v381o"
    slots = {
        x["task"]: x["slot"]
        for x in map(json.loads, (root / "progress.jsonl").read_text().splitlines())
        if x["event"] == "generate"
    }
    actions = read(ART / "decision-impact.json")["rows"]
    stats = Counter()
    rows = {}
    for q, row in actions.items():
        records = {}
        for arm in "BA":
            key = q + arm
            req = read(next((root / "generation/OSA" / key).glob("calls/OSA/*/request.json")))
            u = json.loads(req["messages"][1]["content"])
            cards = u.pop("experience", [])
            raw = digest(req)
            req["messages"][1]["content"] = u
            records[arm] = dict(
                full=raw, other=digest(req), card_ids=[c["id"] for c in cards], slot=slots[key]
            )
        assert not records["B"]["card_ids"] and records["B"]["other"] == records["A"]["other"]
        same = records["A"]["full"] == records["B"]["full"]
        assert same == (row["tag"] == "identical")
        valid = all(row["result"][arm]["status"] == "valid" for arm in "BA")
        if not same and valid:
            new = [row["result"][arm]["additional_scopes"] > 0 for arm in "BA"]
            stats[str(new)] += 1
        rows[q] = dict(
            arm=records, same=same, same_slot=records["A"]["slot"] == records["B"]["slot"]
        )
    print(stats, [(k, x["same_slot"]) for k, x in rows.items() if x["same"]])
    fixed(ART / "stability.json", dict(both_valid_distinct_inputs=dict(stats), rows=rows))


if __name__ == "__main__":
    main()
