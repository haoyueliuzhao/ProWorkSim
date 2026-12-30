"""Pair and audit v374 using the repaired cell. No hidden feedback in review packets."""

import csv, json, sys, hashlib
from pathlib import Path
from collections import defaultdict, Counter

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from native_v374 import r, ART as PLAN
from curate_v372 import fixed

OUT = PLAN.parent / "local-v374-audit"
ROOT = r.DATA / "runs"
PRIVATE = ROOT / "v374-blind"


def read(p):
    return json.loads(p.read_bytes())


def folder(task, arm):
    root = "local-v374r1" if (task, arm) == ("django__django-12304", "F-37402") else "local-v374"
    return ROOT / root / "generation" / arm / task


def label(i):
    return (
        i if i.startswith("django") else i.split("__")[1].split("-")[0] + "-" + i.split("-")[1][:8]
    )


def code(x):
    return hashlib.sha256(str(x).encode()).hexdigest()[:10]


def dump(path, rows):
    with path.open("w") as f:
        w = csv.DictWriter(
            f, fieldnames=list(dict.fromkeys(k for x in rows for k in x)), lineterminator="\n"
        )
        w.writeheader()
        w.writerows(rows)


def actors(t):
    return {e["actor"] for e in t if e["event_type"] == "action"}


def exposure(t, m):
    for e in t:
        if e["actor"] != m:
            continue
        if e["event_type"] == "presented":
            return e["event_id"]
        if e["event_type"] != "context_presented":
            continue
        if e.get("mail"):
            return e["event_id"]
        for ref in e.get("visible_evidence_ids", []):
            if ref.startswith("F"):
                return e["event_id"]
            if ref.startswith("E") and ref[1:].isdigit():
                src = t[int(ref[1:]) - 1]
                if src["actor"] != m and src["event_type"] in (
                    "artifact_review",
                    "check_result",
                    "send",
                    "artifact_checkpoint",
                ):
                    return e["event_id"]
    return None


def actions(t):
    return Counter(
        x["operation"] if x["status"] != "rejected" else "rejected"
        for x in t
        if x["event_type"] == "organization_result"
    )


def classification(row, t, items, d):
    mem = actors(t)
    seen = {m: exposure(t, m) for m in mem}
    own = {
        m: next(
            (
                x["event_id"]
                for x in t
                if x["actor"] == m and x["event_type"] == "independent_inspection"
            ),
            None,
        )
        for m in mem
    }
    obj = []
    for x in items:
        m = x["author"]
        first = own.get(m)
        contact = seen.get(m)
        independent = bool(first and first < x["source"] and (not contact or x["source"] < contact))
        z = dict(
            ref=code((x["task"], x["arm"], x["source"])),
            task=label(x["task"]),
            arm=x["arm"],
            author=m,
            kind=x["kind"],
            source=x["source"],
            shown=x["delivered"],
            finding=x["reference"],
            start=first,
            contact=contact,
            before_contact=independent,
            duplicate_key=x["exact_repeat"],
            application=x["used_event"],
        )
        e = t[x["source"] - 1]
        assert x["delivered"] > x["source"] and e["actor"] == m
        if x["kind"] == "test":
            z["outcome"] = e["result"].get("test_run", {}).get("status", e["status"])
        if x["used_event"]:
            z["applied_tree_matches_final"] = int(
                t[x["used_event"] - 1]["project_version"] == read(d / "terminal.json")["tree"]
            )
            z["later_checks_on_applied_version"] = sum(
                q["actor"] == "A"
                and q["event_type"] == "check_result"
                and q["project_version"] == t[x["used_event"] - 1]["project_version"]
                and bool(q["tests"])
                for q in t[x["used_event"] :]
            )
        obj.append(z)
    checks = [x for x in t if x["event_type"] == "artifact_review"]
    cnt = actions(t)
    evidence = sum(bool(v) for v in own.values())
    result = dict(
        task=label(row["task"]),
        arm=row["arm"],
        benchmark=row["benchmark"],
        correct=row["correct"],
        tokens=row["tokens"],
        members=len(mem),
        inspections=evidence,
        materials=len(obj),
        early=sum(x["before_contact"] for x in obj),
        fresh_key=sum(x["before_contact"] and not x["duplicate_key"] for x in obj),
        applied=sum(bool(x["application"]) for x in obj),
        reviews=len(checks),
        bad_target=sum(x["status"] == "invalid_target" for x in checks),
    )
    result.update(
        {
            k: cnt[k]
            for k in (
                "KEEP",
                "ADD_MEMBER",
                "REVISE_ASSIGNMENT",
                "FOCUS_OWNER",
                "PAUSE",
                "RESUME",
                "END",
                "ROUTE",
                "rejected",
            )
        }
    )
    cost = Counter()
    for f in d.glob("calls/*/*/response.json"):
        cost[f.parents[1].name] += read(f)["usage"]["total_tokens"]
    assert sum(cost.values()) == row["tokens"]
    result.update(
        owner_tokens=cost["A"], peer_tokens=sum(cost[m] for m in "BCD"), osa_tokens=cost["OSA"]
    )
    return obj, result


def analyze():
    base = ROOT / "v374-measure-reconciled"
    assert (
        r.digest(base / "paired.json")
        == read(PLAN.parent / "local-v374-recovery/reconciled.json")["panel_sha256"]
    )
    info = defaultdict(list)
    for x in read(base / "information.json"):
        info[x["task"], x["arm"]].append(x)
    data = read(base / "paired.json")["scored"]
    runs = []
    mat = []
    for x in data:
        d = folder(x["task"], x["arm"])
        t = read(d / "timeline.json")
        found, summary = classification(x, t, info[x["task"], x["arm"]], d)
        runs.append(summary)
        mat.extend(found)
    assert len(mat) == len(set(v["ref"] for v in mat)) == 312 and len(runs) == 144
    dump(OUT / "runs.csv", runs)
    dump(OUT / "materials.csv", mat)
    first = {}
    for z in sorted(mat, key=lambda x: x["shown"]):
        if z["before_contact"] and not z["duplicate_key"]:
            first.setdefault((z["task"], z["arm"]), z)
    pairs = defaultdict(dict)
    for (name, arm), z in first.items():
        pairs[name, arm.split("-")[1]][arm[0]] = z
    paired = {k: v for k, v in pairs.items() if len(v) == 2}
    print("first", Counter(g[0] for i, g in first), "paired", len(paired))
    chosen = {v["ref"]: "paired" for pair in paired.values() for v in pair.values()}
    for z in mat:
        if z["application"]:
            chosen.setdefault(z["ref"], "applied")
    fixed(
        OUT / "sample.json",
        dict(
            rule="First before-contact nonduplicate object per arm if both arms eligible in task-seed, plus every application",
            selection=chosen,
        ),
    )
    for g in "SFD":
        sub = [x for x in runs if x["arm"][0] == g]
        print(
            g,
            "runs",
            len(sub),
            "receiving",
            sum(x["materials"] > 0 for x in sub),
            "early",
            sum(x["early"] > 0 for x in sub),
            sum(x["early"] for x in sub),
            "apply",
            sum(x["applied"] for x in sub),
        )


if __name__ == "__main__":
    analyze()
