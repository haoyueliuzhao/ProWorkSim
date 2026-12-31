"""Read-only G1 score reconciliation and adoption checks before transfer."""

from collections import Counter
from source_v377 import ROOT, ART, OLD, read, fixed
from results_v376 import summarize
import re


def diagnosis(d):
    s = "\n".join(p.read_text(errors="replace") for p in sorted(d.glob("*.tail")))
    for key, regex in [
        (
            "environment",
            r"failed to create new OS thread|network is unreachable|no such host|temporarily unavailable|dial tcp|out of memory",
        ),
        (
            "go_build",
            r"build failed|undefined:|unknown field|syntax error:|not enough arguments|too many arguments|cannot use",
        ),
        ("go_assertion", r"--- FAIL: Test"),
        ("js_reference", r"ReferenceError:"),
        ("python_import", r"ImportError:|ModuleNotFoundError:"),
        ("python_name", r"NameError:"),
        ("go_module", r"go.work file: open"),
    ]:
        if re.search(regex, s, re.I):
            return key
    return "review"


def audit():
    plan = read(OLD / "G1.json")
    table = read(OLD / "cohorts.json")
    ids = {x["iid"]: x["row"] for x in read(OLD / "catalog.json")["rows"]}
    out = summarize(ROOT.parent, plan, table)
    assert len(out["pairs"]) == 60
    negatives = []
    applications = []
    ops = Counter()
    outcome = Counter()
    full = Counter()
    xfer = Counter()
    for path in sorted(ROOT.glob("*.json")):
        if path.name == "manifest.json":
            continue
        data = read(path)
        i, s = data["iid"], data["seed"]
        for a in ("S", "D0"):
            d = ROOT.parent / "scores" / f"{a}-{s}" / i
            if read(d / "score.json")["parsed"] == 0:
                negatives.append(dict(row=ids[i], arm=a, seed=s, signal=diagnosis(d)))
        t = data["arms"]["D0"]["trace"]
        d = ROOT.parent / "generation" / f"D0-{s}" / i
        events = read(d / "timeline.json")
        local = Counter(
            e.get("operation", e["status"])
            for e in events
            if e["event_type"] == "organization_result"
        )
        ops.update(local)
        outcome["recruited" if local["ADD_MEMBER"] else "solo"] += 1
        full["both_correct"] += int(
            all(x["trace"]["official"] and x["trace"]["submitted"] for x in data["arms"].values())
        )
        for item in t["findings"]:
            if item["kind"] != "send":
                continue
            ref = item["ref"]
            e = events[item["event"] - 1]
            if e["target"] != "A":
                xfer["other_target"] += 1
                continue
            xfer["direct"] += 1
            xfer["visible_id"] += int(item["presented"] is not None)
            xfer["sdk_mail"] += int(
                any(
                    ref in z.get("mail", [])
                    for z in events
                    if z["actor"] == "A" and z["event_type"] == "context_presented"
                )
            )
            xfer["drafts"] += int(bool(e.get("has_patch")))
            if not item["applied"]:
                continue
            tl = read(d / "inflight.json")["timeline"]
            reg = tl["registry"]
            v = next(x for x in reg["items"].values() if ref in x["deliveries"])
            exact = read(d / "terminal.json")["tree"] == v["tree"]
            same = tl["current"]["A"] == read(d / "terminal.json")["tree"]
            blobs = (
                sum(
                    bool(h and h == reg["current_files"]["A"].get(k)) for k, h in v["files"].items()
                )
                if same
                else None
            )
            applications.append(
                dict(
                    row=ids[i],
                    seed=s,
                    member=e["actor"],
                    ref=ref,
                    sent=item["event"],
                    visible=item["presented"],
                    applied=item["applied"],
                    product=v["kinds"],
                    version_kept=exact,
                    retained_file_count=blobs,
                    files=len(v["files"]),
                    D0=t["official"],
                    S=data["arms"]["S"]["trace"]["official"],
                )
            )
    assert len(negatives) == len(out["requires_review"])
    report = dict(
        arms=out["arms"],
        by_pair=out["wins_by_seed_pair"],
        by_task=out["tasks"],
        score_review=negatives,
        ops=ops,
        roster=outcome,
        transfer=xfer,
        applications=applications,
        signal_counts=Counter(x["signal"] for x in negatives),
    )
    fixed(ART / "G1-audit.json", report)
    print(ops, outcome, xfer, report["signal_counts"])
    for x in applications:
        print(
            x["row"],
            x["seed"],
            x["product"],
            x["version_kept"],
            x["retained_file_count"],
            x["D0"],
            x["S"],
        )


if __name__ == "__main__":
    audit()
