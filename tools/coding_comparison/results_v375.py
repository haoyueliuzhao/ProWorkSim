"""Join labels only after the independent reviews. Task is the replication unit."""

from collections import Counter, defaultdict
from pathlib import Path
from statistics import median
import csv, sys, json

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from collaboration_v375 import OUT, ROOT, read, label, folder, fixed, dump, PRIVATE, r


def rows(p):
    with p.open() as f:
        return list(csv.DictReader(f))


def review():
    index = read(OUT / "selection.json")
    reviews = {}
    for b in OUT.glob("blind*.json"):
        entries = read(b)
        assert not set(entries) & set(reviews)
        reviews.update(entries)
    assert set(index) == set(reviews)
    findings = []
    records = rows(OUT / "materials.csv")
    for m in records:
        key = m["ref"]
        if key not in index:
            continue
        assert r.digest(PRIVATE / (key + ".json")) == index[key]["digest"]
        b = reviews[key]
        assert all(b[i] in [0, 1, None] for i in ("new", "valid", "used")) and b["why"]
        if m["application"]:
            assert b["used"] == 1
        if not index[key]["first"]:
            continue
        assert m["before_contact"] == "True" and m["duplicate_key"] == "False"
        judge = (
            "confirmed"
            if b["new"] == b["valid"] == 1
            else "negative"
            if 0 in (b["new"], b["valid"])
            else "unknown"
        )
        findings.append(
            dict(
                ref=key,
                task=m["task"],
                arm=m["arm"],
                source=m["source"],
                shown=m["shown"],
                kind=m["kind"],
                status=judge,
                **b,
            )
        )
    assert len(findings) == len(set((x["task"], x["arm"]) for x in findings)) == 36
    dump(OUT / "first-review.csv", findings)
    return findings


def run():
    findings = review()
    panel = read(ROOT / "v374-measure-reconciled/paired.json")["scored"]
    detail = {(label(x["task"]), x["arm"]): x for x in panel}
    mats = defaultdict(list)
    for row in rows(OUT / "materials.csv"):
        mats[row["task"], row["arm"]].append(row)
    bytask = defaultdict(dict)
    receipt = Counter()
    summary = {}
    changes = []
    allrows = rows(OUT / "runs.csv")
    for arm in "SFD":
        group = [x for x in allrows if x["arm"][0] == arm]
        agg = Counter()
        times = Counter()
        returns = Counter()
        ops = Counter()
        for x in group:
            name = x["task"]
            g, seed = x["arm"].split("-")
            row = detail[name, x["arm"]]
            iid = row["task"]
            run = folder(iid, x["arm"])
            ev = read(run / "timeline.json")
            objs = mats[name, x["arm"]]
            comp = detail[name, "S-" + seed]["correct"]
            bytask[name][arm + seed[-1]] = row["correct"]
            agg.update(
                {
                    k: int(x[k])
                    for k in (
                        "correct",
                        "tokens",
                        "owner_tokens",
                        "peer_tokens",
                        "osa_tokens",
                        "applied",
                        "materials",
                        "inspections",
                        "reviews",
                        "bad_target",
                        "early",
                        "fresh_key",
                    )
                }
            )
            agg.update(
                delivered=int(row["delivery"] == "SUBMITTED"),
                code=row["code"],
                single_actor=int(x["members"] == "1"),
                with_materials=bool(objs),
                with_early=int(x["early"]) > 0,
                with_application=int(x["applied"]) > 0,
            )
            marks = [
                e["event_id"]
                for e in ev
                if e["event_type"] == "artifact_checkpoint"
                and e["actor"] == "A"
                and e["status"] == "created"
            ]
            add = [
                e["event_id"]
                for e in ev
                if e["event_type"] == "organization_result"
                and e.get("operation") == "ADD_MEMBER"
                and e["status"] == "activated"
            ]
            times[
                "no_add"
                if not add
                else "no_snapshot"
                if not marks
                else "after_last_snapshot"
                if add[0] > marks[-1]
                else "before_first_snapshot"
                if add[0] < marks[0]
                else "between_snapshots"
            ] += 1
            timing = (
                "none"
                if not objs
                else "no_snapshot"
                if not marks
                else "late"
                if min(int(m["shown"]) for m in objs) > marks[-1]
                else "before_first"
                if min(int(m["shown"]) for m in objs) < marks[0]
                else "intermediate"
            )
            ops.update(
                {
                    k: int(x[k])
                    for k in (
                        "KEEP",
                        "ADD_MEMBER",
                        "FOCUS_OWNER",
                        "END",
                        "PAUSE",
                        "RESUME",
                        "ROUTE",
                        "REVISE_ASSIGNMENT",
                        "rejected",
                    )
                }
            )
            if row["correct"] != comp:
                changes.append(
                    dict(
                        task=name,
                        arm=x["arm"],
                        correct=row["correct"],
                        S=comp,
                        first_add=add[0] if add else None,
                        first_version=marks[0] if marks else None,
                        last_version=marks[-1] if marks else None,
                        first_material=min((int(z["shown"]) for z in objs), default=None),
                        timing=timing,
                        applied=x["applied"],
                    )
                )
            for e in ev:
                if e["event_type"] == "assignment_result":
                    returns[e["status"] + "/" + e["reason"]] += 1
                if e["event_type"] in ("artifact_review", "check_result"):
                    v = e.get("result", e)
                    tr = v.get("test_run")
                    if not tr:
                        continue
                    receipt[e["event_type"] + "/" + tr["status"]] += 1
                    if tr["duration"] is not None:
                        receipt["attempted"] += 1
                        if not tr.get("environment_hash"):
                            receipt["without_environment"] += 1
            if objs:
                times["material_" + timing] += 1
        labeled = [x for x in findings if x["arm"][0] == arm]
        confirms = [x for x in labeled if x["status"] == "confirmed"]

        def solved(x):
            return detail[x["task"], x["arm"]]["correct"]

        summary[arm] = dict(
            totals=agg,
            median_tokens=median(int(x["tokens"]) for x in group),
            consistency=Counter(sum(v[arm + j] for j in "12") for v in bytask.values()),
            timing=times,
            assignments=returns,
            operations=ops,
            first=Counter(x["status"] for x in labeled),
            first_used=sum(x["used"] == 1 for x in confirms),
            first_used_and_correct=sum(x["used"] == 1 and solved(x) for x in confirms),
            correct_if_application=sum(int(x["correct"]) for x in group if int(x["applied"])),
        )
    cohorts = []
    for name, row in sorted(bytask.items()):
        cohorts.append(
            dict(task=name, **{a: "".join(str(row[a + j]) for j in "12") for a in "SFD"})
        )
    for a, b in [("D", "S"), ("F", "S"), ("D", "F")]:
        pairs = [(x[a][j], x[b][j]) for x in cohorts for j in (0, 1)]
        summary[a + "-" + b] = dict(
            pairs=Counter("win" if v > w else "loss" if v < w else "tie" for v, w in pairs),
            task_delta=Counter(x[a].count("1") - x[b].count("1") for x in cohorts),
        )
    assert sum(summary[a]["totals"]["correct"] for a in "SFD") == 84
    dump(OUT / "paired-tasks.csv", cohorts)
    dump(OUT / "discordant.csv", changes)
    summary["receipts"] = receipt
    fixed(OUT / "audit.json", json.loads(json.dumps(summary)))
    print(json.dumps(summary))


if __name__ == "__main__":
    run()
