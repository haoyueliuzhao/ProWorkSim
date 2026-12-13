"""Join immutable v314 worker observations and post hoc Verified receipts by task and arm."""

from collections import Counter
import csv
import hashlib
import json
from itertools import combinations
from math import comb
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "artifacts/osa-complement-v314"
ARMS = "ABCD"


def read(path):
    return json.loads(path.read_bytes())


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def examine(r):
    folder = ROOT / r["source"]
    task = r["task"]
    arm = r["arm"]
    result = read(folder / "endpoints.json")
    code, delivery = result["code"], result["delivery"]
    lock = read(folder / "episode/closure/lock.json")
    submitted = lock["submitted"]
    assert submitted == r["profile"]["submitted"]
    assert digest(folder / "locked.patch") == code["patch"]
    assert code["source_reference"] == r["final_source"]
    assert code["status"] == "official_report" and type(code["resolved"]) is bool
    assert (
        submitted
        and delivery["tree"] == code["tree"]
        and delivery["patch"] == code["patch"]
        and delivery["resolved"] == code["resolved"]
        and lock["same_tree"]
    ) or (not submitted and delivery["status"] == "no_legal_delivery" and not delivery["resolved"])
    receipt = ROOT / code["receipt"]
    assert receipt.parent.parts[-3:] == (OUT.name, arm, task)
    (report,) = receipt.parent.rglob("report.json")
    check = read(report)[task]
    assert check["patch_successfully_applied"] and not check.get("infra_failure")
    assert check["resolved"] == code["resolved"] == read(receipt)["resolved"]
    failed = {k: check["tests_status"][k]["failure"] for k in ("FAIL_TO_PASS", "PASS_TO_PASS")}
    assert code["resolved"] == (not any(failed.values()))
    timeline = r["timeline"]
    final = [e for e in timeline if e["at"] in r["final_version_tests"]]
    state = "untested" if not final else ("pass" if final[-1]["passed"] else "nonpass")
    if final and not final[-1]["counts"]["tests_run"]:
        state = "zero_cases"
    executions = [e for e in timeline if "passed" in e and (e["counts"]["tests_run"] or 0) > 0]

    def selections(actor):
        return {json.dumps(e["selection"], sort_keys=True) for e in executions if e["who"] == actor}

    peer = [
        m for m in r["claims"] if m["sender"] == "member_002" and m["recipient"] == "member_001"
    ]
    shown = [m["presented"] for m in peer if m["presented"] is not None]
    edits = [e["at"] for e in timeline if e.get("path") and e["who"] == "member_001"]
    # Count unique incoming index entries on actual owner wires, not repeats.
    index = {}
    if arm in "CD":
        for f in (folder / "episode/api").glob("*/request.json"):
            x = read(f)["payload"]
            if x["member_id"] != "member_001" or not x["wire"].get("tools"):
                continue
            card = json.loads(x["wire"]["messages"][-1]["content"])
            for item in card["task_context"]["evidence_view"]["delivered_peer_references"]:
                index[item["sequence"]] = item.get("reference")
    # An earlier test on identical files is not a test on the final version.
    same_content = []

    def load_tree(ref):
        root = (
            folder
            / "episode/prepared/world/control/versions"
            / ref["object_id"]
            / ref["version_id"]
        )
        (path,) = root.glob("*.json")
        return read(path)

    if not final:
        prior = [e for e in executions if e["who"] == "member_001" and e.get("source")]
        if prior:
            last = load_tree(r["final_source"])
            same_content = [e["at"] for e in prior if load_tree(e["source"]) == last]
    cost = r["provider"]["nanoyuan"]
    return dict(
        task=task,
        arm=arm,
        code=int(code["resolved"]),
        submitted=int(submitted),
        delivered=int(delivery["resolved"]),
        correct_unsubmitted=int(code["resolved"] and not submitted),
        wrong_submitted=int(submitted and not code["resolved"]),
        final_check=state,
        identical_prior_content_checks=same_content,
        peer_index_entries=len(index) if arm in "CD" else None,
        peer_index_fixed_refs=sum(bool(ref) for ref in index.values()) if arm in "CD" else None,
        final_test_steps=[e["at"] for e in final],
        last_edit=max(edits, default=None),
        peer_sent=len(peer),
        peer_presented=len(shown),
        first_seen=min(shown, default=None),
        before_first_edit=int(bool(shown and edits and min(shown) <= min(edits))),
        by_last_edit=int(bool(shown and edits and min(shown) <= max(edits))),
        peer_distinct_selection=int(bool(r["staff_comparison"]["peer_only_selections"])),
        signer_integrated=[
            e["at"] for e in timeline if e["tool"] == "integrate_patch" and e["who"] == "member_001"
        ],
        effective_tests=len(executions),
        peer_checked=int(bool(selections("member_002"))),
        peer_distinct_effective=int(bool(selections("member_002") - selections("member_001"))),
        tests=len([e for e in timeline if "passed" in e]),
        tokens=r["logical_tokens"],
        branch_nanoyuan=cost,
        failed=failed,
        patch=code["patch"],
        report=str(report.relative_to(ROOT)),
        report_hash=digest(report),
    )


def contrast(rows, key, a, b):
    diff = [branches[b][key] - branches[a][key] for branches in rows.values()]
    w, l = diff.count(1), diff.count(-1)
    # Two-sided exact sign test on discordant task pairs, descriptive only.
    p = min(1, 2 * sum(comb(w + l, i) for i in range(min(w, l) + 1)) / 2 ** (w + l))
    return dict(gains=w, losses=l, ties=diff.count(0), net_pp=100 * (w - l) / len(rows), p_exact=p)


def main():
    raw = read(OUT / "audit.json")
    tasks = list(raw["paired_complete_tasks"])
    assert len(tasks) == 12 and not raw["errors"]
    controls = read(OUT.parent / "osa-team-v312/controls.json")
    assert {(x["task"], x["control"], x["result"]["resolved"]) for x in controls} == {
        (k, c, c == "gold") for k in tasks for c in ["gold", "empty"]
    }
    data = [examine(r) for r in raw["rows"] if r["arm"] in list(ARMS)]
    assert len(data) == 48
    rows = {t: {e["arm"]: e for e in data if e["task"] == t} for t in tasks}
    groups = {}
    for a in ARMS:
        items = [u[a] for u in rows.values()]
        summary = {
            k: sum(r[k] for r in items)
            for k in (
                "code",
                "submitted",
                "delivered",
                "correct_unsubmitted",
                "wrong_submitted",
                "effective_tests",
                "peer_checked",
                "peer_distinct_effective",
                "tests",
                "tokens",
                "peer_sent",
                "peer_presented",
                "before_first_edit",
                "by_last_edit",
                "peer_distinct_selection",
            )
        }
        summary["teams_reached"] = sum(bool(r["peer_presented"]) for r in items)
        summary["mean_tokens"] = summary["tokens"] / len(tasks)
        summary["mean_tokens_per_delivery"] = (
            summary["tokens"] / summary["delivered"] if summary["delivered"] else None
        )
        summary["logical_yuan"] = raw["logical_costs"][a]
        summary["last_public_check"] = dict(
            Counter((r["final_check"] + "_" + str(r["code"])) for r in items)
        )
        groups[a] = summary
    pairs = {
        key: {b + "-" + a: contrast(rows, key, a, b) for a, b in combinations(ARMS, 2)}
        for key in ["code", "delivered", "submitted"]
    }
    effects = {}
    for k in ("code", "delivered", "submitted", "mean_tokens"):
        a, b, c, d = [groups[m][k] / (1 if k == "mean_tokens" else len(tasks)) for m in ARMS]
        effects[k] = dict(
            prompt=(b - a + d - c) / 2,
            view=(c - a + d - b) / 2,
            interaction=d - b - c + a,
            joint=d - a,
        )
    result = dict(
        scope="post hoc grading of the 48 original frozen windows only",
        source_sha256=digest(OUT / "audit.json"),
        groups=groups,
        pairs=pairs,
        effects=effects,
        rows=rows,
    )
    (OUT / "official-comparison.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    )
    with (OUT / "official-traces.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(data[0]), lineterminator="\n")
        w.writeheader()
        for u in rows.values():
            for a in ARMS:
                w.writerow(
                    {
                        k: json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v
                        for k, v in u[a].items()
                    }
                )
    print(json.dumps(groups, ensure_ascii=False))
    print(pairs["code"]["D-A"], pairs["delivered"]["D-A"], effects)


if __name__ == "__main__":
    main()
