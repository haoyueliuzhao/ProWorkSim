"""Compare actual request bodies, decisions, graph versions and gate traces."""

from collections import defaultdict
from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_live_fit_v310 as prior
from run_reassess_v310_1 import ARM, DEST, GEN, PLAN, TASKS, V, old, base, revised


def stream(file):
    if file.exists():
        with file.open() as data:
            for line in data:
                if line.strip():
                    yield json.loads(line)


def measure(row):
    return dict(
        organization_calls=row["by_part"].get("OSA", {}).get("calls", 0),
        organization_tokens=row["by_part"].get("OSA", {}).get("tokens", 0),
        logical_tokens=row["logical_with_opening"],
        cash=row["nanoyuan"] / 1e9,
        decisions=row["observed"]["decisions"],
        code=row["code"],
        delivery=row["delivery"],
    )


def verify(ep, row):
    def require(valid, why):
        if not valid:
            raise ValueError(why)

    entries = list(stream(ep / "gate.jsonl"))
    fit = {x["step"]: x["opportunity"] for x in stream(ep / "fit.jsonl")}
    require(entries and [x["step"] for x in entries] == list(fit), "observer coverage")
    by_step = {x["step"]: x for x in entries}
    graph = list(stream(ep / "graph-history.jsonl"))
    workers = {x["opportunity"]: x for x in graph if x["reason"] == "worker"}
    osa = {x["opportunity"] for x in graph if x["reason"] in ("OSA", "committed_graph_version")}
    decisions = {d["step"]: d for d in row["decisions"]}
    requests = defaultdict(list)
    for f in (ep / "osa-api").glob("*/request.json"):
        body = old.read(f)
        packet = json.loads(body["payload"]["wire"]["messages"][-1]["content"])
        trigger = packet["project"]["trigger"]
        step = trigger["step"]
        require(step in decisions and fit[step]["id"] == trigger["id"], "unattributed API call")
        requests[step].append(body["physical_id"])
    require(set(decisions) == {k for k, v in fit.items() if v}, "dispatch mismatch")
    suppressed = []
    for step, e in by_step.items():
        require(bool(fit[step]) == e["live_gate"], "gate trace mismatch")
        require(workers[step]["version"] == e["version"], "graph snapshot mismatch")
        if not e["suppressed"]:
            require(e["same_proposal"], "unexpected change outside suppression")
            continue
        p = e["prior_step"]
        previous = decisions[p]
        require(previous["applied"] and previous["after"] == e["version"], "unrelated version")
        require(previous["operations"] == e["prior_receipt"]["completed"], "operation mismatch")
        require(
            not e["event"] and not e["observation"] and e["ok"] and e["action"] in revised.PRIVATE,
            "non-private or failed action",
        )
        require({**e["before"], "version": e["version"]} == e["after"], "workload drift")
        require(
            e["old_gate"] and step not in decisions and step not in requests and step not in osa,
            "suppressed step reached controller",
        )

        def next_assessment(fresh):
            for t in sorted(requests):
                if t <= step:
                    continue
                if fresh and not (by_step[t]["observation"] or by_step[t]["event"]):
                    continue
                return dict(
                    step=t,
                    action=by_step[t]["action"],
                    decision=decisions[t]["status"],
                    calls=len(requests[t]),
                    signals=by_step[t]["signals"],
                )
            return None

        suppressed.append(
            dict(
                step=step,
                action=e["action"],
                after_change=p,
                following=next_assessment(False),
                new_evidence=next_assessment(True),
            )
        )
    return dict(
        observed=len(entries),
        old_opportunities=sum(x["old_gate"] for x in entries),
        live_opportunities=len(decisions),
        suppressed=suppressed,
        calls_per_step={s: len(v) for s, v in sorted(requests.items())},
        actual_api_calls=sum(map(len, requests.values())),
        decision_steps_without_call=sorted(set(decisions) - set(requests)),
        trace=entries,
    )


def main():
    report = old.bind(prior.summarize_live, V=V, PLAN=PLAN, TASKS=TASKS, GEN=GEN, DEST=DEST)(True)
    (row,) = report["rows"]
    if row["status"] == "closed":
        ep = GEN / ARM / row["task"] / "episode"
        baseline = next(
            x for x in old.read(base.DEST / "audit.json")["rows"] if x["task"] == row["task"]
        )
        if baseline["opening_hash"] != row["opening_hash"]:
            raise ValueError("different opening")
        report["comparison"] = dict(historical=measure(baseline), live=measure(row))
        report["gate"] = verify(ep, row)
        report["cleanup"] = old.read(ep / "actor/cleanup.json")
        print(
            report["comparison"],
            {k: v for k, v in report["gate"].items() if k not in ("trace", "calls_per_step")},
        )
    old.save(DEST / "audit.json", report)
    print(
        report["total"],
        report["audit_flags"],
        report["cumulative_settled"],
        report["cumulative_pending"],
    )


if __name__ == "__main__":
    main()
