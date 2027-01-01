"""Paired, masked adjudication of the same 15 development windows."""

from collections import Counter
import sys
from inputs_v380 import ART, CACHE, OLD, PRIOR, read, fixed, digest, compile_card
from inputs_v379 import r
from review_v379 import check
from confirm_v379 import eligible


def mask():
    opts = read(PRIOR / "typed-options.json")
    cfg = read(ART / "source.json")
    root = r.DATA / "runs"
    old = {z["window"]: z for z in read(OLD / "verification.json")["rows"] if z["arm"] == "M9"}
    entries = {}
    index = {}
    for w, row in cfg["cases"].items():
        p = read(PRIOR / f"inputs/{w}.json")
        assert row["old"] == digest(p)
        p["before"]["routable"] = opts[w]["routes"]
        for v in ("379", "380"):
            raw = read(root / f"local-v{v}m/generation/M9/{w}/summary.json")
            assert raw["projection"] == row["old" if v == "379" else "projection"]
            k = "J" + digest([v, w, raw["request"]])[:10]
            c = raw["card"]
            try:
                if v == "380":
                    c = compile_card(p, opts[w], c)
                gate = "invalid_json" if raw.get("invalid") else check(p, c)
            except ValueError as ex:
                if str(ex) not in ("schema", "invalid_observation", "unavailable citation"):
                    raise
                gate = str(ex)
            if v == "379":
                assert old[w]["gate"] == gate
            index[k] = dict(
                w=w,
                version=v,
                gate=gate,
                sha=digest(raw["card"]),
                finish=raw["finish"],
                usage={
                    key: raw["usage"][key]
                    for key in ("total_tokens", "prompt_tokens", "completion_tokens")
                },
            )
            if gate != "eligible":
                continue
            keys = dict.fromkeys(p["decision"] + c["source"])
            entries[k] = dict(
                draft=c,
                before={
                    key: p["before"][key]
                    for key in [
                        "facts",
                        "triggers",
                        "tools",
                        "organization",
                        "routable",
                        "owner_known",
                        "artifact",
                    ]
                },
                events={
                    key: {
                        f: y for f, y in p["events"][key].items() if f not in ("event_id", "time")
                    }
                    for key in keys
                },
            )
    fixed(CACHE / "blind.json", dict(sorted(entries.items())))
    fixed(CACHE / "key.json", index)
    print(len(entries), Counter((x["version"], x["gate"]) for x in index.values()))


def report():
    entries = read(CACHE / "blind.json")
    index = read(CACHE / "key.json")
    judges = [read(CACHE / f"judge-{letter}.json") for letter in "ab"]
    assert entries.keys() == judges[0].keys() == judges[1].keys()
    counts = {}
    accepted = {}
    for v in ("379", "380"):
        c = Counter()
        for k, row in index.items():
            if row["version"] != v:
                continue
            c.update(row["usage"])
            c[row["gate"]] += 1
            c["n"] += 1
            ballots = [j[k] for j in judges] if k in entries else []
            votes = list(map(eligible, ballots))
            row.update(ballots=ballots, votes=votes, confirmed=votes == [True, True])
            if votes:
                c["disagree"] += votes[0] != votes[1]
                c["confirmed"] += row["confirmed"]
                c["facts_both_full"] += all(z["scores"][0] == 2 for z in ballots)
                if row["confirmed"]:
                    accepted[k] = entries[k]["draft"]
        assert c["n"] == 15
        counts[v] = dict(c)
    fixed(ART / "review.json", dict(records=index, summary=counts, accepted=accepted))
    print(counts)


if __name__ == "__main__":
    {"mask": mask, "report": report}[sys.argv[1]]()
