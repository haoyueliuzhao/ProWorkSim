"""Join two frozen blind labels to subsequent observable actions, never to the prompts."""

import csv
from collections import Counter
from blind_v3567 import read, save, OUT, PRIVATE, DATA, calls, actions
from hashlib import sha256


def join():
    alpha, beta, info = [read(PRIVATE / (name + ".json")) for name in ("alpha", "beta", "key")]
    assert alpha.keys() == beta.keys() == info.keys()
    for rid, meta in read(OUT / "pack.json").items():
        assert (
            sha256((PRIVATE / "blind" / (rid + ".json")).read_bytes()).hexdigest() == meta["sha256"]
        )
    rows = []
    traces = {}
    runs = {}
    for k, v in info.items():
        a, b = alpha[k], beta[k]
        for y in (a, b):
            assert (
                len(y) == 6
                and y[0] in ("new", "confirm", "repeat", "wrong", "irrelevant", "unknown")
                and set(y[1:5]) <= set("YN?")
            )
        d = DATA / "generation" / v["arm"] / v["task"]
        if d not in traces:
            traces[d] = read(d / "timeline.json"), calls(d)
        events, idx = traces[d]
        cutoff = v["presented"]
        recv = (
            next(
                (
                    x
                    for x in events
                    if x["event_type"] == "action"
                    and x["actor"] == "A"
                    and v["request"] in x["requests"]
                ),
                None,
            )
            if cutoff
            else None
        )
        # Same-batch sends and team member clocks need not be ordered by completion.
        if cutoff:
            assert recv
        later = [
            x for x in events if recv and x["event_id"] >= recv["event_id"] and x["actor"] == "A"
        ]

        def find(key):
            return next((x["event_id"] for x in later if x["event_type"] == key), None)

        later_calls = [
            (e, n, args)
            for e in later
            if e["event_type"] == "action"
            for n, args in actions(e, idx)
        ]
        exact = next(
            (
                e["event_id"]
                for e, n, arg in later_calls
                if (n == "share" and arg.get("reply_to") == v["target"])
                or (
                    n in ("apply_artifact", "public_test", "record_evidence")
                    and arg.get("finding") == v["target"]
                )
            ),
            None,
        )
        record = dict(
            id=k,
            task=v["task"],
            arm=v["arm"],
            kind=v["kind"],
            item=v["target"],
            event=v["event"],
            presented=cutoff,
            request=v["request"],
            tree=v["tree"],
            next_action=recv["event_id"] if recv else None,
            tool=",".join(recv["tools"]) if recv else None,
            explicit_reference=exact,
            subsequent_change=find("private_snapshot"),
            subsequent_check=find("check_result"),
            effect="unknown",
            classification=a[0] if a[0] == b[0] else "disputed",
        )
        for tag, y in (("alpha", a), ("beta", b)):
            record.update(
                {
                    tag + "_" + name: item
                    for name, item in zip(
                        ("class", "verifiable", "correct", "relevant", "actionable", "reason"), y
                    )
                }
            )
        rows.append(record)
    with (OUT / "review.csv").open("w") as stream:
        w = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    for d in (DATA / "generation").glob("B2_*/*"):
        events = read(d / "timeline.json")
        x = [r for r in rows if r["task"] == d.name and r["arm"] == d.parent.name]
        runs[d.parent.name + "/" + d.name] = dict(
            messages=sum(r["kind"] == "message" for r in x),
            reviews=sum(r["kind"] == "review" for r in x),
            presented=sum(bool(r["presented"]) for r in x),
            other_transfers=[
                s["event_id"]
                for s in events
                if s["event_type"] == "send" and s["actor"] == "B" and s["mode"] != "explicit"
            ],
        )
    assert len(runs) == 24
    save(OUT / "cases.json", runs)
    for kind in ("message", "review"):
        subset = [r for r in rows if r["kind"] == kind]
        print(
            kind,
            Counter(r["classification"] for r in subset),
            Counter(
                r["alpha_correct"] + r["beta_correct"]
                for r in subset
                if r["classification"] == "new"
            ),
        )
        print(
            {
                f: sum(bool(r[f]) for r in subset)
                for f in (
                    "presented",
                    "explicit_reference",
                    "subsequent_change",
                    "subsequent_check",
                )
            }
        )
    print("direct mapping", len({r["request"] for r in rows if r["request"]}))


if __name__ == "__main__":
    join()
