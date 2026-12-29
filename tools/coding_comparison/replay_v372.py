"""Replay only recorded pre-decision contexts and actual public worker-visible diagnostics."""

import json
from collections import Counter
from observe_g2_v371 import ART, project, read
from lessons_v371 import r
from proworksim_coding import advice, evidence, runtime_contract

OUT = ART.parent / "local-v372"
# Human-readable G1 retrospective annotations. Never loaded into G3 policy.
SCOPES = {
    "astra-T01": "reverted",
    "astra-T04": "setup",
    "astra-T10": "import",
    "astra-T18": "probe",
    "9b-T10": "import",
    "astra-T19": "paired_pass",
    "astra-T09": "inconclusive",
}


def issues(root):
    tests = {}
    for arm, task, n, expected in [
        ("D0", "django__django-11551", 788, "import_error"),
        ("D9", "django__django-15315", 450, "zero_collected"),
    ]:
        d = root / "generation" / (arm + "-37101") / task
        record = read(d / "timeline.json")[n - 1]["result"]

        def display():
            for path in sorted(d.glob("calls/B/*/request.json")):
                if record["probe_blob"] not in path.read_text():
                    continue
                for m in read(path)["messages"]:
                    if m["role"] != "tool" or record["probe_blob"] not in str(m):
                        continue
                    for v in m["content"]:
                        try:
                            o = json.loads(v["text"])
                        except (ValueError, TypeError, KeyError):
                            continue
                        if isinstance(o, dict) and o.get("same_added_test") == record["probe_blob"]:
                            return o

        x = display()
        runs = [dict(tree=i["tree"], output=i["tail"], exit_code=i["exit_code"]) for i in x["runs"]]
        y = evidence.structured_check(
            dict(record, runs=runs, mode=record["method"]),
            dict(command="python tests/runtests.py --noinput --parallel 1", runner="django"),
            x["checkout"],
            x["checkout"],
        )
        z = evidence.check_feedback(y)
        assert z["outcome"] == z["baseline_outcome"] == expected and not z["counted"], z
        tests[task] = dict(event=n, old=x["verification"], new=z)
    d = r.DATA / "runs/local-v371g1/generation/D0-37101/django__django-15022"
    req = read(d / "timeline.json")[932]["request"]
    x = next(z for z in (read(p) for p in d.glob("calls/A/*/response.json")) if z["id"] == req)
    assert runtime_contract.reconsider_decline(x, dict(finish=True, decline=True))
    tests["django__django-15022"] = dict(
        event=933, eligible_for_one_reconsideration=True, outcome="unknown"
    )
    return tests


def replay(root):
    books = {
        a: project(read(ART / "G1" / f"{b}-frozen.json"), "G1")
        for a, b in [("DA", "astra"), ("D9", "9b")]
    }
    tally = {a: Counter() for a in books}
    for task, arm in read(ART / "g2.json")["jobs"]:
        group = arm.split("-")[0]
        if group not in books:
            continue
        cards = [dict(c, scope=SCOPES.get(c["id"], "any")) for c in books[group]]
        d = root / "generation" / arm / task
        ev = read(d / "timeline.json")
        reg = read(d / "organization.json")["registry"]
        results = {
            read(p)["id"]: p.with_name("request.json") for p in d.glob("calls/OSA/*/response.json")
        }
        history = []
        done = set()
        cnt = tally[group]
        for e in ev:
            if e["event_type"] != "partner_decision" or e["source_event"] in done:
                continue
            n = e["source_event"]
            done.add(n)
            state = json.loads(read(results[e["request"]])["messages"][1]["content"])
            files = next(
                (
                    item["files"]
                    for item in reg["items"].values()
                    if item["tree"] == state["owner_tree"]
                    and item["author"] == "A"
                    and item["created"] < n
                ),
                {},
            )
            reasons = advice.conditions(state, ev[: n - 1], advice.source_key(files))
            selected, meta = advice.select(cards, reasons, history)
            keys = [row["id"] for row in selected]
            cnt.update(keys)
            cnt.update(
                windows=1,
                slots=len(keys),
                shown=int(bool(keys)),
                repeat=int(bool(keys and history and keys == history[-1]["experience_ids"])),
            )
            history.append(dict(experience_ids=keys, **meta))
    return tally


if __name__ == "__main__":
    root = r.DATA / "runs/local-v371g2"
    result = dict(checks=issues(root), replay=replay(root))
    r.write(OUT / "replay.json", result)
    print(result["replay"])
