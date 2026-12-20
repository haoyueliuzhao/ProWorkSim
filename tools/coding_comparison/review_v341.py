"""Match decisions against pre-inference labels, without interpreting private reasoning."""

from collections import Counter
from pathlib import Path
import sys

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE.parent), str(ROOT / "src")]
from native_v341 import (
    verify_reviews,
    ART,
    SAVE,
    PLAN,
    ARMS,
    read,
    write,
    point,
    digest,
    LABELS,
    parse,
)
from proworksim_coding.windows import exchange

RUN = ROOT / "runs/local-v341"


def analyze():
    labels = verify_reviews()
    plan = read(PLAN)
    records = read(RUN / "summary.json")
    assert [[x["key"], x["condition"]] for x in records] == plan["jobs"]
    fields = [*LABELS, "accept"]
    consensus = {
        k: {f: sorted(set(a[f]) & set(b[f])) for f in fields} for k, (a, b) in labels.items()
    }
    candidates = []
    for r in records:
        k, a = r["key"], r["condition"]
        if r.get("technical_unknown"):
            r.update(decision=dict(action="unknown"), usage={})
        else:
            (f,) = (RUN / "generation" / a / k).glob("calls/OSA/*/response.json")
            ans = read(f)
            req = read(f.with_name("request.json"))
            frozen = SAVE / k / (a + ".json")
            assert digest(frozen) == plan["files"][str(frozen.relative_to(ROOT))]
            assert all(req[name] == v for name, v in read(frozen).items())
            assert (
                ans["id"] == r["response_id"]
                and ans["usage"]["total_tokens"] == r["usage"]["total_tokens"]
            )
            if r["decision"]["action"] != "invalid":
                assert parse(ans, req) == r["decision"]
        d = r["decision"]
        r["votes"] = {
            key: sum(
                d.get("operation" if key == "accept" else key) in reviewer[key]
                for reviewer in labels[k]
            )
            for key in fields
        }
        if (
            a == "T2"
            and r["votes"]["accept"] == 2
            and r.get("order")
            and plan["checks"][k]["restorable"]
        ):
            t, _ = point(k)
            h = exchange(t)
            presented = any(
                x["current_patch_for_review"] and x["available"] and x["recipient_active"]
                for x in h.values()
            )
            live = (
                presented
                or any(not x["available"] and x["recipient_active"] for x in h.values())
                or t.current[t.plan["integrator"]] != t.task["base_tree"]
            )
            if live:
                candidates.append(
                    dict(key=k, operation=d["operation"], current_patch_seen=presented)
                )
    candidates.sort(key=lambda r: (not r["current_patch_seen"], int(r["key"][1:])))

    def result(rows):
        return dict(
            n=len(rows),
            action_counts=dict(Counter(x["decision"]["action"] for x in rows)),
            schedule_only=sum(
                x["decision"]["action"] == "KEEP" and bool(x.get("order")) for x in rows
            ),
            unsupported_changes=sum(
                x["decision"]["action"] == "CHANGE" and x["votes"]["accept"] == 0 for x in rows
            ),
            both={key: sum(x["votes"][key] == 2 for x in rows) for key in fields},
            either={key: sum(x["votes"][key] > 0 for x in rows) for key in fields},
            **{
                k: sum(x["usage"].get(k, 0) for x in rows)
                for k in ("prompt_tokens", "completion_tokens", "total_tokens")
            },
        )

    table = {}
    for a in ARMS:
        rows = [x for x in records if x["condition"] == a]
        table[a] = dict(total=result(rows), prior=result(rows[:8]), extra=result(rows[8:]))
    return dict(arms=table, consensus=consensus, candidates=candidates, records=records)


if __name__ == "__main__":
    d = analyze()
    write(ART / "decision-audit.json", d)
    for a, v in d["arms"].items():
        print(a, v["total"])
    print(d["candidates"])
