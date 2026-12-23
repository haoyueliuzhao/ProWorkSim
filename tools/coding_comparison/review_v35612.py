"""Paired development results. Never use partial output as a zero or count the old prefix twice."""

from collections import Counter
from pathlib import Path
import json

from audit_v35611 import handoffs
from review_v35611 import IID, reassigned
from measure_v351 import load
from measure_v3569 import measure

CODE = Path(__file__).resolve().parents[2]
ART = CODE / "artifacts/local-v35612"
BASE = ART.parent / "local-v35611"
RUN = CODE.parent / "ProWorkSim/runs/local-v356r12"


def checks(events):
    c = Counter()
    for e in events:
        tag = e["event_type"]
        if tag == "public_test_arguments":
            if e["status"] != "valid":
                c["rejected"] += 1
            elif e["mode"] == "find":
                c["find"] += 1
            else:
                c["requested"] += 1
        elif tag == "artifact_review" or (
            tag == "check_result" and e.get("method") in {"selection", "run", "compare"}
        ):
            result = e.get("result") or e
            c["receipts"] += 1
            c[result["status"]] += 1
            if result["status"] in {"passed", "failed"} and (result.get("tests") or 0) > 0:
                c["counted"] += 1
                ref = result.get("reference") or {}
                if (
                    ref.get("tests")
                    and ref.get("status") in {"passed", "failed"}
                    and ref["tree"] != e["project_version"]
                    and ref.get("invocation") == result.get("invocation")
                ):
                    c["compared"] += 1
                    c["changed_status"] += int(ref["status"] != result["status"])
        elif tag == "check_result":
            c["terminal_" + e["status"]] += 1
    c["missing"] = max(0, c["requested"] - c["receipts"])
    c["excess"] = max(0, c["receipts"] - c["requested"])
    return c


def paired(rows, previous, skip=()):
    current = {
        (x["task"], x["group"]): x
        for x in rows
        if x["task"] not in skip and x["code"] is not None and x["success"] is not None
    }
    out = {}

    def compare(label, pairs):
        diff = {i: int(left["success"]) - int(right["success"]) for i, left, right in pairs}
        out[label] = dict(
            n=len(diff),
            wins=list(diff.values()).count(1),
            ties=list(diff.values()).count(0),
            losses=list(diff.values()).count(-1),
            by_issue=diff,
            left_tokens=sum(left["tokens"] for _, left, _ in pairs),
            right_tokens=sum(right["tokens"] for _, _, right in pairs),
        )

    for k in "SF":
        compare(
            "D-" + k,
            [
                (i, x, current[i, k])
                for (i, g), x in current.items()
                if g == "D" and (i, k) in current
            ],
        )
    for k in "SFD":
        compare(
            k + "-previous",
            [(i, x, previous[g]["cells"][i]) for (i, g), x in current.items() if g == k],
        )
    return out


def review():
    plan = load(ART / "protocol.json")
    prev = load(BASE / "review.json")["with_continuation"]
    scores = measure(RUN, plan)
    panel = scores["rows"]
    completed = []
    assignments = []
    telemetry = {"new": Counter(), "previous": Counter()}
    for row in panel:
        iid, k = row["task"], row["group"]
        d = RUN / "generation" / k / iid
        if not (d / "terminal.json").is_file():
            continue
        if not row["accounted"] or row["tokens"] > plan["team_tokens"]:
            raise ValueError((k, iid, "token mismatch"))
        oldrun = "local-v356r11c" if (iid, k) == (IID, "S") else "local-v356r11"
        old = RUN.parent / oldrun / "generation" / k / iid
        past = checks(load(old / "timeline.json"))
        current = checks(load(d / "timeline.json"))
        telemetry["new"].update(current)
        telemetry["previous"].update(past)
        completed.append(dict(task=iid, group=k, new=current, previous=past))
        if row["reassigned"]:
            assignments.extend(
                dict(task=iid, **a) for a in reassigned(d, handoffs(d)["assignments"])
            )
    return dict(
        scores=scores,
        matched=paired(panel, prev),
        without_reconstruction=paired(panel, prev, {IID}),
        verification=telemetry,
        completed_checks=completed,
        assignments=assignments,
        scope="All scored tasks including KEEP. Verification compared on completed cells; previous Django S uses its reconstructed timeline once. No causal attribution from a handoff alone.",
    )


if __name__ == "__main__":
    print(json.dumps(review(), ensure_ascii=False, indent=2))
