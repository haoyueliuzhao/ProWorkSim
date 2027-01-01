"""Estimate how well the frozen request checks reproduce recorded live validation."""

from collections import Counter
from inputs_v381 import ART, read, fixed, r
from pairs_v381 import accepted


def main(*, include_suspended=True):
    table = {}
    for group in ("376g1", "377g2"):
        summary = Counter()
        misses = Counter()
        examples = []
        for d in sorted((r.DATA / f"runs/local-v{group}/generation").glob("D*/*")):
            events = read(d / "timeline.json")
            records = {x["request"]: x for x in events if x["event_type"] == "partner_decision"}
            if len(records) != sum(x["event_type"] == "partner_decision" for x in events):
                raise ValueError("duplicate request")
            for path in sorted(d.glob("calls/OSA/*/response.json")):
                reply = read(path)
                if reply["id"] not in records:
                    continue
                e = records.pop(reply["id"])
                status, op = accepted(
                    read(path.with_name("request.json")), reply, include_suspended=include_suspended
                )
                summary[e["status"] + "_" + status] += 1
                if bool(op) != (e["status"] == "accepted"):
                    reason = e.get("error", "")[:90]
                    misses[reason] += 1
                    if len(examples) < 12:
                        examples.append(
                            dict(
                                iid=d.name,
                                arm=d.parent.name,
                                request=e["request"],
                                event=e["event_id"],
                                logged=e["status"],
                                replayed=status,
                                error=reason,
                            )
                        )
            if records:
                raise ValueError("missing request")
        table[group] = dict(rows=dict(summary), unmatched=dict(misses), examples=examples)
        print(group, summary, misses.most_common(3))
    fixed(ART / ("parity-corrected.json" if include_suspended else "parity.json"), table)


if __name__ == "__main__":
    import sys

    main(include_suspended="--original" not in sys.argv)
