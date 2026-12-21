"""Offline collaboration records. Keep provenance and negative cases, never write to a prompt."""

from collections import Counter, defaultdict
from hashlib import sha256
import json
from audit_v353_final import ROOT, RUN, production, read

ART = ROOT / "artifacts"
OUT = ART / "local-v357-history"
RUNS = ("351", "353", "353r1", "353r2", "355")


def fingerprint(p):
    return sha256(p.read_bytes()).hexdigest()


def extract(tag, path):
    task = path.parent.name
    arm = path.parent.parent.name
    meta = read(path.with_name("arm.json"))
    term = read(path)
    panel = RUN / ("local-v" + tag)
    score_file = panel / "scores" / arm / task / "score.json"
    code = read(score_file)["resolved"]
    prediction = read(path.with_name("prediction.json"))
    patch = prediction["model_patch"].encode("utf8", "surrogateescape")
    timeline = path.with_name("timeline.json")
    events = read(timeline)
    reg = read(path.with_name("organization.json"))["registry"]
    assert prediction["instance_id"] == task
    assert term["tokens"] == meta["logical"]
    (export,) = [e for e in events if e["event_type"] == "export"]
    assert sha256(patch).hexdigest() == term["digest"] == export["digest"]
    assert reg["export_tree"] == export["project_version"] == term["tree"]
    assert export["actor"] == reg["export_owner"]
    (opening,) = [e for e in events if e["event_type"] == "opening"]
    branch = max(e["event_id"] for e in events if e["event_type"] == "resume")
    post = events[branch:]
    checks = [
        e
        for e in post
        if e["event_type"] == "check_result"
        and e["status"] in ("passed", "failed")
        and (e.get("tests") or 0) > 0
        and e["project_version"] == term["tree"]
    ]
    chain = []
    for fid, r in reg["receipts"].items():
        item = reg["items"][r["artifact"]]
        sent = events[r["sent"] - 1]
        assert (sent["actor"], sent["target"], sent["finding"]) == (
            r["author"],
            r["recipient"],
            fid,
        )
        files = item["files"]
        retained = (
            bool(files) and files.items() <= reg["current_files"].get(export["actor"], {}).items()
        )
        assert retained == r["files_in_export"]
        shown = r["file_seen"] if files else r["seen"]
        if r["integrated"]:
            assert r["sent"] <= r["applied"] <= r["integrated"] < export["event_id"]
        kept = bool(r["integrated"] and retained)
        after = [
            e["event_id"]
            for e in checks
            if kept
            and e["event_id"] > r["integrated"]
            and e["status"] == "passed"
            and e["actor"] == export["actor"]
        ]
        chain.append(
            dict(
                id=fid,
                artifact=r["artifact"],
                kind="source"
                if any(production(p) for p in files)
                else "other_patch"
                if files
                else "report",
                producer=r["author"],
                recipient=r["recipient"],
                version=item["tree"],
                sent=r["sent"],
                shown=shown,
                applied=r["applied"],
                integrated=r["integrated"],
                retained=kept,
                owner_pass_after=after[:1],
            )
        )
    finish = term["explicit_finish"] and term["termination"] == "finished" and term["finished"]
    result = (
        "unknown"
        if type(code) is not bool
        else "wrong_code"
        if not code
        else "correct_delivery"
        if finish
        else "correct_no_delivery"
    )
    active = [
        dict(
            event=e["event_id"],
            origin=e["source_event"],
            dimensions=e.get("structural", []),
            order=e.get("order", []),
        )
        for e in post
        if e["event_type"] == "transition" and e["status"] == "ACTIVE"
    ]
    roles = opening["graph"]["team"]
    used = any(x["kind"] == "source" and x["retained"] and x["owner_pass_after"] for x in chain)
    group = "v351" if tag == "351" else "v355" if tag == "355" else "v353"
    return dict(
        key=f"{group}/{task}/{arm}",
        run=tag,
        issue=task,
        seed=meta["seed"],
        origin=dict(
            directory=str(path.parent.relative_to(ROOT)),
            timeline=fingerprint(timeline),
            grade=fingerprint(score_file),
            patch=term["digest"],
            tree=term["tree"],
            opening=meta["opening"].get("hash"),
        ),
        initial=dict(
            owner=opening["graph"]["integrator"],
            roles=[(x["member"], x["role"]) for x in roles],
            fallback=any(e["event_type"] == "opening_fallback" for e in events),
        ),
        active=active,
        invalid_assessments=sum(
            e["event_type"] == "assessment" and e["status"] == "invalid" for e in post
        ),
        transfers=chain,
        owner=export["actor"],
        finish=finish,
        stop=term["termination"],
        outcome=result,
        tokens=term["tokens"],
        review_priority=bool(used and result == "correct_delivery"),
        eligible=bool(result != "unknown" and not (tag == "351" and arm.startswith("S"))),
    )


def main():
    OUT.mkdir(exist_ok=True)
    seen = set()
    panel = defaultdict(list)
    errors = []
    per_run = {}
    for tag in RUNS:
        base = RUN / ("local-v" + tag) / "generation"
        count = Counter()
        for p in sorted(base.glob("*/*/terminal.json")):
            x = extract(tag, p)
            assert x["key"] not in seen
            seen.add(x["key"])
            panel[x["issue"]].append(x)
            count[x["outcome"]] += 1
        per_run[tag] = count
        for p in sorted(base.glob("*/*/interruption.json")):
            errors.append(dict(directory=str(p.parent.relative_to(ROOT)), **read(p)))
    assert len(seen) == 216 and len(errors) == 2
    held = {x["task"] for x in read(ART / "local-v356/reserve.json")["rows"]}
    dev = set(read(ART / "local-v356/protocol.json")["tasks"])
    assert not held.intersection(panel)
    rows = [x for issue in sorted(panel) for x in panel[issue]]
    with (OUT / "records.jsonl").open("w") as out:
        for x in rows:
            print(json.dumps(x, separators=(",", ":")), file=out)
    result = dict(
        sources=per_run,
        protocol_hashes={
            tag: fingerprint(ART / ("local-v" + tag) / "protocol.json") for tag in RUNS
        },
        excluded_interruptions=errors,
        distinct_tasks=len(panel),
        records=len(rows),
        eligible=sum(x["eligible"] for x in rows),
        panel_overlap=len(dev.intersection(panel)),
        holdout_overlap=0,
        tasks_with_eligible_records=sum(any(x["eligible"] for x in xs) for xs in panel.values()),
        stage_only=["349", "350", "352-R", "354-R", "354-E"],
        online_use=False,
    )
    buckets = defaultdict(Counter)
    for x in rows:
        if not x["eligible"]:
            continue
        links = [a for a in x["transfers"] if a["kind"] == "source"]
        s = buckets[x["outcome"]]
        s.update(
            cells=1,
            sent=bool(links),
            presented=any(a["shown"] for a in links),
            applied=any(a["applied"] for a in links),
            integrated=any(a["integrated"] for a in links),
            retained=any(a["retained"] for a in links),
            owner_rechecked_pass=any(a["owner_pass_after"] for a in links),
        )
    result["source_cells"] = buckets
    result["review_first"] = [x["key"] for x in rows if x["review_priority"]]
    (OUT / "summary.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
