"""Join the v317 closeout with separately verified grading and chronological review.
No API, Docker, or mutations of the previous run. Judgments are keyed by issue and action.
"""

from pathlib import Path
import csv
import json
from collections import Counter
from hashlib import sha256
import re

ROOT = Path(__file__).resolve().parents[2]
V = "osa-complement-v317"
G = ROOT / "runs/coding-baselines-25-20261130/generation" / V
OUT = ROOT / "artifacts" / V
A = "member_001"
B = "member_002"
ARMS = "ABCD"
EDITS = {"write_file", "create_file", "delete_file", "rename_file", "replace_file"}
LOOKUP = {"read_file", "search_file", "search_repository", "list_files"}


def read(p):
    return json.loads(p.read_bytes())


def is_test(path):
    return any(
        s in ("test", "tests", "testing")
        or s.startswith(("test_", "py3_test_"))
        or s.endswith("_test.py")
        for s in path.split("/")
    )


def decisions(ep):
    ok = {
        r["opportunity"]: r["evidence"]["details"]
        for r in map(json.loads, (ep / "graph-history.jsonl").open())
        if r["reason"] == "worker"
    }
    result = []
    bad = set()
    for e in map(json.loads, (ep / "runtime/experience.jsonl").open()):
        p = e["payload"]
        if e["kind"] == "model_format_error":
            bad.add(p["call_id"])
        if e["kind"] != "model_response":
            continue
        n = int(p["opportunity_id"].rsplit("-", 1)[-1])
        if n <= 4:
            continue
        msg = p["response"]["choices"][0]["message"]
        calls = msg.get("tool_calls") or []
        for c in calls:
            fn = c["function"]
            try:
                args = json.loads(fn["arguments"])
            except ValueError:
                args = None
            result.append(
                dict(
                    n=n,
                    member=e["worker_id"],
                    tool=fn["name"],
                    id=p["call_id"],
                    ok=ok.get(n, {}).get("ok") is True and ok[n]["action"] == fn["name"],
                    keys=sorted(args) if isinstance(args, dict) else None,
                )
            )
    for r in result:
        r["format_error"] = r.pop("id") in bad
    return result


def resolved_pair(i, arm, folder, ends, rescore):
    """Select the registered grading correction only for the original byte-identical inputs."""
    if rescore and i == rescore["instance"]:
        assert rescore["revision"] == V + "-rename-r1" and i == "astropy__astropy-7336"
        assert rescore["gold"]["resolved"] is True and rescore["empty"]["resolved"] is False
        lock = rescore["locks"][arm]
        for endpoint in ("code", "delivery"):
            end = ends[endpoint]
            assert (end["tree"], end["patch"]) == (lock["tree"], lock["patch"])
        assert sha256((folder / "locked.patch").read_bytes()).hexdigest() == lock["patch"]
        result = rescore["results"][arm]["resolved"]
        assert type(result) is bool
        return result, result
    return ends["code"]["resolved"], ends["delivery"]["resolved"]


def record(i, arm, t, common, rescore, review):
    ep = G / arm / i / "episode"
    status = read(ep.parent / "generation-status.json")
    ends = read(ep.parent / "endpoints.json")
    assert status["status"] == t["status"] == "closed"
    assert t["tokens"] == common["logical_tokens"] + status["actual_usage"]["settled"]["tokens"]
    for endpoint in ("code", "delivery"):
        assert t[endpoint] == ends[endpoint]["resolved"]
    raw = [t["code"], t["delivery"]]
    code, delivery = resolved_pair(i, arm, ep.parent, ends, rescore)
    assert type(code) is bool and type(delivery) is bool
    calls = decisions(ep)
    timeline = t["timeline"]
    edits = [e for e in timeline if e["who"] == A and e["tool"] in EDITS]
    prod = [e["at"] for e in edits if e.get("path") and not is_test(e["path"])]
    checks = t["checks"]
    final = [c for c in checks if c["exact_final"]]
    fc = final[-1] if final else None
    final_state = "missing" if not fc else "zero_or_unknown" if not fc["cases"] else fc["status"]
    peer_checks = [c for c in checks if c["member"] == B and (c["cases"] or 0) > 0]
    submitted = t["products"]["submitted"]
    assert not delivery or submitted
    peer = []
    for m in t["messages"]:
        if m["sender"] != B or m["recipient"] != A:
            continue
        n = m["step"]
        v = m["presented"]
        assert not v or v > n
        cites = set(
            map(
                int,
                re.findall(r"\btest[_ ]sequence\s*(?:[:=#]\s*)?(\d{1,10})\b", m["statement"], re.I),
            )
        )
        bound = [
            c["sequence"]
            for c in peer_checks
            if c["sequence"] < m["sequence"] and c["sequence"] in cites
        ]
        peer.append(
            dict(
                sent=n,
                shown=v,
                sequence=m["sequence"],
                message_hash=m["message_hash"],
                own_positive_citations=bound,
                receipt_ids_before=[
                    c["sequence"] for c in peer_checks if c["sequence"] < m["sequence"]
                ],
                owner_production_before=[k for k in prod if v and k < v],
                owner_production_after=[k for k in prod if v and k >= v],
                owner_tests_added_after=[
                    e["at"] for e in edits if v and e["at"] >= v and is_test(e.get("path") or "")
                ],
            )
        )
    shown = min([x["shown"] for x in peer if x["shown"]], default=None)
    owner_to_peer = [m["presented"] for m in t["messages"] if m["sender"] == A and m["presented"]]
    final_patch = ep.parent / "locked.patch"
    dropped = (
        [
            s
            for s in re.findall(
                r"^diff --git a/(.+?) b/.*\ndeleted file mode",
                final_patch.read_text(errors="replace"),
                re.M,
            )
            if is_test(s)
        ]
        if final_patch.exists()
        else []
    )
    submit = [c for c in calls if c["tool"] == "submit_integration" and c["member"] == A]
    features = dict(
        peer_positive_test=bool(peer_checks),
        peer_own_test_before_first_message=bool(peer and peer[0]["receipt_ids_before"]),
        peer_own_cited_test=any(m["own_positive_citations"] for m in peer),
        peer_observation_before_direct_reply=any(
            c["member"] == B
            and c["ok"]
            and c["tool"] in LOOKUP
            and c["n"] < min(owner_to_peer, default=10000)
            for c in calls
        ),
        peer_to_owner=bool(peer),
        shown=bool(shown),
        before_first_production=bool(shown and prod and shown <= min(prod)),
        after_last_production=bool(shown and prod and shown > max(prod)),
        owner_production_after=bool(shown and any(n >= shown for n in prod)),
        final_pass=final_state == "PASSED",
        final_contrast=bool(
            fc
            and fc["status"] == "PASSED"
            and fc["cases"]
            and fc["comparison"].get("failure_to_pass")
        ),
        peer_patch_in_submission=bool(t["products"]["adopted"]),
        peer_test_contrast=any(c["comparison"].get("failure_to_pass") for c in peer_checks),
        submit_format_error=any(c["format_error"] for c in submit),
        code_without_delivery=code and not delivery,
    )
    for n in review.get("shown", []):
        assert n in [x["shown"] for x in peer], (i, arm, n)
    for n in review.get("action", []):
        assert any(e["who"] == A and e["at"] == n for e in timeline), (i, arm, n)
    return dict(
        task=i,
        arm=arm,
        raw_code=raw[0],
        raw_delivery=raw[1],
        code=code,
        submitted=submitted,
        delivery=delivery,
        source="rename-r1" if i == rescore["instance"] else "original",
        tokens=t["tokens"],
        termination=status["termination"],
        logical_nanoyuan=common["actual_usage"]["settled"]["nanoyuan"]
        + status["actual_usage"]["settled"]["nanoyuan"],
        physical_branch_nanoyuan=status["actual_usage"]["settled"]["nanoyuan"],
        logical_seconds=t["seconds"] + common["finished"] - common["started"],
        wire=t["wire"],
        features=features,
        first_presentation=shown,
        peer_messages=peer,
        owner_edits=[(e["at"], e.get("path")) for e in edits],
        adopted=t["products"]["adopted"],
        checks=checks,
        final_state=final_state,
        removed_tests=dropped,
        submit_attempts=submit,
        errors=dict(Counter(c["tool"] for c in calls if c["format_error"])),
        review=review,
    )


def main():
    d = read(G / "mechanism-review.json")
    assert d["queue"]["complete"] and not d["held"]
    revision = read(OUT / "rename-rescore.json")
    assert revision["gold"]["resolved"] and not revision["empty"]["resolved"]
    reviews = read(OUT / "review-notes.json")
    rows = []
    prefixes = {}
    for i, r in d["rows"].items():
        if not r["environment_qualified"]:
            assert not r["arms"]
            continue
        assert len({t["checkpoint"] for t in r["arms"].values()}) == 1
        p = "prefix-dependency-r1" if "recovery" in r else "prefix"
        common = read(G / p / i / "generation-status.json")
        prefixes[i] = dict(
            tokens=common["logical_tokens"],
            paid=common["actual_usage"]["settled"]["nanoyuan"],
            actions=r["initial_actions"],
            early_exchange=r["early_exchange"],
        )
        for a in ARMS:
            rows.append(record(i, a, r["arms"][a], common, revision, reviews[i][a]))
    assert (
        sum(p["paid"] for p in prefixes.values()) + sum(r["physical_branch_nanoyuan"] for r in rows)
        == d["paid"]
    )
    counts = {}
    for a in ARMS:
        group = [r for r in rows if r["arm"] == a]
        counts[a] = dict(
            n=len(group),
            **{
                k: sum(r[k] for r in group)
                for k in [
                    "code",
                    "submitted",
                    "delivery",
                    "tokens",
                    "logical_nanoyuan",
                    "logical_seconds",
                ]
            },
            peer_messages=sum(len(r["peer_messages"]) for r in group),
            shown_messages=sum(bool(m["shown"]) for r in group for m in r["peer_messages"]),
            outcomes=Counter(r["final_state"] for r in group),
            features={k: sum(r["features"][k] for r in group) for k in group[0]["features"]},
            errors=sum((Counter(r["errors"]) for r in group), Counter()),
            review=Counter(r["review"].get("type", "no_positive_attribution") for r in group),
        )
    result = dict(
        stage=V,
        settled=d["paid"],
        balance=d["remaining"],
        paired=len(prefixes),
        counts=counts,
        prefixes=prefixes,
        rows=rows,
    )
    (OUT / "review-final.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    compact = []
    for r in rows:
        line = {k: v for k, v in r.items() if not isinstance(v, (list, dict))}
        compact.append(
            {
                **line,
                **r["features"],
                "peer_message_count": len(r["peer_messages"]),
                "review": r["review"].get("type", "no_positive_attribution"),
                "note": r["review"].get("note", ""),
            }
        )
    with (OUT / "review-final.csv").open("w", encoding="utf-8-sig", newline="") as out:
        w = csv.DictWriter(out, fieldnames=list(compact[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(compact)
    print([(a, t["code"], t["delivery"]) for a, t in counts.items()])


if __name__ == "__main__":
    main()
