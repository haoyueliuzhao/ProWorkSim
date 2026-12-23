"""Post-run comparison. Read frozen results and public events only, without inference."""

import csv
import json
from collections import Counter
from pathlib import Path

from measure_v351 import load
from measure_v3569 import measure

ROOT = Path(__file__).resolve().parents[2]
RUN = ROOT.parent / "ProWorkSim/runs/local-v356r9a"
OUT = ROOT / "artifacts/local-v3569"


def write(name, rows):
    with (OUT / name).open("w") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def compare():
    plan = load(OUT / "protocol.json")
    m = measure(RUN, plan)
    assert all(r["accounted"] and r["code"] is not None for r in m["rows"])
    assert len(m["rows"]) == len({(r["task"], r["group"]) for r in m["rows"]}) == 18
    cells = []
    decisions = []
    by_task = {}
    for r in m["rows"]:
        g, iid = r["group"], r["task"]
        by_task.setdefault(iid, {})[g] = r
        d = RUN / "generation" / g / iid
        t = load(d / "timeline.json")
        term = load(d / "terminal.json")
        score = next((RUN / "scores" / g / iid).rglob("report.json"))
        tests = load(score)[iid]["tests_status"]
        usage = r["usage"]
        calls = Counter(p.parents[1].name for p in d.glob("calls/*/*/response.json"))
        ids = [
            e["event_id"] for e in t if e["event_type"] == "private_snapshot" and e["actor"] == "A"
        ]
        checks = [
            e["event_id"]
            for e in t
            if e["event_type"] == "check_result"
            and e["actor"] == "A"
            and e["project_version"] == term["tree"]
            and e["status"] in ("passed", "failed")
            and e.get("tests")
        ]
        cells.append(
            dict(
                task=iid,
                arm=g,
                code=r["code"],
                submitted=r["delivery"],
                correct_delivery=r["success"],
                stop=r["termination"],
                minutes=round(r["seconds"] / 60, 2),
                tokens=r["tokens"],
                inputs=usage["input"],
                outputs=usage["output"],
                A=usage["A"],
                B=usage.get("B", 0),
                OSA=usage.get("OSA", 0),
                A_calls=calls["A"],
                B_calls=calls["B"],
                OSA_calls=calls["OSA"],
                tree=term["tree"],
                A_changes=ids,
                A_final_counted_checks=checks,
                missing_target=tests["FAIL_TO_PASS"]["failure"],
                regression=tests["PASS_TO_PASS"]["failure"],
            )
        )
        for e in t:
            if e["event_type"] != "partner_decision":
                continue
            assert g == "D"
            req = next(
                p.with_name("request.json")
                for p in d.glob("calls/OSA/*/response.json")
                if load(p)["id"] == e["request"]
            )
            context = json.loads(load(req)["messages"][1]["content"])
            trigger = t[e["sources"][-1] - 1]
            previous = next(
                (
                    x
                    for x in reversed(t[: e["event_id"] - 1])
                    if x["actor"] == "B" and x["event_type"] == "action"
                ),
                {},
            )
            after = [
                x
                for x in t
                if x["actor"] == "B"
                and x["event_type"] == "action"
                and x["event_id"] > e["event_id"]
            ]
            peer_first = next(
                (x["event_id"] for x in t if x["actor"] == "A" and x["event_type"] == "presented"),
                None,
            )
            shown = next(
                (
                    x["event_id"]
                    for x in t
                    if x["actor"] == "A"
                    and x["event_type"] in ("presented", "review_presented")
                    and x.get("source_event") in e["sources"]
                ),
                None,
            )
            decisions.append(
                dict(
                    task=iid,
                    signal=trigger.get("mode", trigger["event_type"]),
                    sources=e["sources"],
                    decision_event=e["event_id"],
                    action=e["operation"],
                    status=e["status"],
                    remaining=context["remaining_team_tokens"],
                    available_candidate=context["available_candidate"],
                    A_tree_is_base=context["owner_tree"] == context["base"],
                    checks_in_input=len(context["recent_checks"]),
                    status_before_review=trigger.get("result", {})
                    .get("reference", {})
                    .get("status"),
                    status_after_review=trigger.get("result", {}).get("status"),
                    previous_B_action=previous.get("tools"),
                    first_message_shown_to_A=peer_first,
                    trigger_shown_to_A=shown,
                    post_B_actions=len(after),
                    post_B_tokens=sum(x["tokens"] for x in after),
                    owner_final_tree_already_present=any(
                        x["actor"] == "A"
                        and x["event_type"] == "private_snapshot"
                        and x["project_version"] == term["tree"]
                        for x in t[: e["event_id"] - 1]
                    ),
                    reason=e.get("arguments", {}).get("reason"),
                )
            )
    write("outcomes.csv", cells)
    write("partner-decisions.csv", decisions)
    write(
        "matched.csv",
        [
            dict(
                task=iid,
                **{
                    f"D_minus_{g}_{k}": int(group["D"][k]) - int(group[g][k])
                    for g in "SF"
                    for k in ("code", "success", "tokens")
                },
            )
            for iid, group in by_task.items()
        ],
    )
    for g in "SFD":
        c = [x for x in cells if x["arm"] == g]
        print(
            g,
            {
                k: sum(x[k] for x in c)
                for k in (
                    "tokens",
                    "A",
                    "B",
                    "OSA",
                    "A_calls",
                    "B_calls",
                    "OSA_calls",
                    "minutes",
                    "submitted",
                )
            },
        )


if __name__ == "__main__":
    compare()
