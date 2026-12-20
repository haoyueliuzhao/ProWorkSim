"""Reconcile public evidence, presentation, real OSA decisions and endpoint per run."""

from collections import Counter
from pathlib import Path
import json
from native_v342 import PROTOCOL, ART, ROOT, read, write, digest
from flow_v341 import report


def inspect(path, condition, plan):
    timeline = read(path / "timeline.json")
    cut = next(x["event_id"] for x in timeline if x["event_type"] == "resume")
    events = timeline[cut:]
    event_for = {rid: e for e in events if e["event_type"] == "action" for rid in e["requests"]}
    event_for.update({e["request"]: e for e in events if e["event_type"] == "assessment"})
    counts = Counter()
    rows = []
    presented = {}
    for f in sorted(path.glob("calls/*/*/response.json")):
        actor = f.parents[1].name
        response = read(f)
        wire = read(f.with_name("request.json"))
        assert wire["seed"] == plan["seed"] and wire["chat_template_kwargs"]["enable_thinking"]
        token = response["usage"]
        counts["input"] += token["prompt_tokens"]
        counts["output"] += token["completion_tokens"]
        counts["calls_" + actor] += 1
        counts["tokens_" + actor] += token["total_tokens"]
        event = event_for[response["id"]]
        row = dict(actor=actor, event=event["event_id"], tokens=token["total_tokens"])
        if actor == "OSA":
            assert condition["dynamic"]
            row.update(
                decision=event["decision"],
                applied=event.get("operation"),
                shared=event["shared_checks"],
            )
            if not condition["automatic"]:
                assert not row["shared"]
        elif wire.get("tools"):
            counts["tool_requests"] += 1
            names = {x["function"]["name"] for x in wire["tools"]}
            assert "public_test" in names
            local, org = wire["messages"][-2:]
            material = json.loads(local["content"].split("\n", 1)[1])
            state = json.loads(org["content"].split("\n")[2])
            coord = state["coordination"]
            assert material["checkout_tree"] == state["current_tree"]
            row.update(
                before=state["current_tree"],
                after=event["project_version"],
                candidate=coord["candidate"],
                tools=event["tools"],
                top=[r["target"] for r in material["suggested_public_targets"]][:3],
            )
            if actor == coord["integrator"]:
                row["reports"] = list(coord.get("peer_reports", {}))
                row["automatic"] = []
                for author, checks in coord["automatic_peer_checks"].items():
                    assert condition["automatic"] and actor != author
                    for check in checks:
                        seq = check["event"]
                        assert (
                            seq < row["event"]
                            and timeline[seq - 1]["actor"] == author
                            and check["tree"] == row["candidate"]
                        )
                        row["automatic"].append(seq)
                        presented[seq] = min(presented.get(seq, row["event"]), row["event"])
                counts["lead_requests_with_auto"] += bool(row["automatic"])
            if coord.get("priority"):
                row["feedback_cue"] = coord["priority"]["finding"]
            for call in response["choices"][0]["message"].get("tool_calls") or []:
                fn = call["function"]
                if fn["name"] == "public_test":
                    counts["public_test_attempts"] += 1
                    try:
                        args = json.loads(fn["arguments"])
                    except ValueError:
                        continue
                    if isinstance(args, dict):
                        row.setdefault("targets", []).append(
                            {k: args.get(k) for k in ("target", "mode")}
                        )
                if fn["name"] == "share":
                    counts["explicit_share_attempts_" + actor] += 1
        else:
            row["non_action"] = True
        rows.append(row)
    counts["unique_auto_presented"] = len(presented)
    markers = []
    for e in events:
        k = e["event_type"]
        if k in {"action", "assignment_presented", "sdk_delivery"}:
            continue
        item = {
            a: v
            for a, v in e.items()
            if a not in {"event_time", "observed_time", "effective_time", "work_package", "request"}
            and v is not None
        }
        if k == "check_result":
            item["lead_first_auto_request_event"] = presented.get(e["event_id"])
        if k == "send":
            counts["messages_" + e["actor"] + "_" + e.get("mode", "unspecified")] += 1
        markers.append(item)
    rows.sort(key=lambda r: r["event"])
    lead = timeline[cut - 1]["target"]
    candidate = next(x["candidate"] for x in rows if "candidate" in x)
    checks = [e for e in events if e["event_type"] == "check_result" and e.get("test_target")]
    end = timeline[-1]["project_version"]

    def first(kind, actor):
        return next(
            (e["event_id"] for e in events if e["actor"] == actor and e["event_type"] == kind), None
        )

    comparison = dict(
        initial=candidate,
        export=end,
        first_lead_edit=first("private_snapshot", lead),
        first_peer_delivery_to_lead=first("presented", lead),
        first_automatic_action=next((x["event"] for x in rows if x.get("automatic")), None),
        public_checks=len(checks),
        paired=sum("reference" in e and bool(e["reference"]) for e in checks),
        duplicate_target_on_same_tree=len(checks)
        - len({(x["test_target"], x["project_version"]) for x in checks}),
        peer_checks_on_export=sum(
            x["actor"] != lead and x["project_version"] == end for x in checks
        ),
        passed_targets_on_export=sorted(
            {
                x["test_target"]
                for x in checks
                if x["status"] == "passed" and x["project_version"] == end
            }
        ),
        initial_failure=[
            x["event_id"]
            for x in checks
            if x["status"] == "failed" and x["project_version"] == candidate
        ],
        overlap_dispatches=sum(x["event_type"] == "parallel_during_test" for x in events),
        actions=Counter(x["decision"]["action"] for x in events if x["event_type"] == "assessment"),
        transitions=Counter(x["status"] for x in events if x["event_type"] == "transition"),
    )
    return dict(counts=counts, requests=rows, events=markers, comparison=comparison)


def main():
    protocol = ART / "recovery.json"
    plan = read(protocol)
    original = ROOT / "runs" / read(PROTOCOL)["run"]
    orig = [json.loads(x) for x in (original / "progress.jsonl").read_text().splitlines()]
    work = ROOT / "runs" / plan["run"]
    log = list(map(json.loads, (work / "progress.jsonl").read_text().splitlines()))
    assert log[-1]["event"] == "finished"
    results = {}
    for iid, arm in plan["jobs"]:
        root = work / "generation" / arm / iid
        times = {e["event"]: e["time"] for e in log if e.get("arm") == arm}
        if not (root / "terminal.json").exists():
            results[arm] = {"unknown": "no terminal"}
            continue
        d = report(arm, protocol=protocol, work=work)
        recovered = plan["recovery"][arm]
        for row in recovered["rows"]:
            copy = root / "calls" / row["member"] / Path(row["path"]).name
            assert (
                digest(copy / "request.json") == row["request"]
                and digest(copy / "response.json") == row["response"]
            )
        old_times = {e["event"]: e["time"] for e in orig if e.get("arm") == arm}
        d["recovery"] = dict(
            reused_calls=len(recovered["rows"]),
            reused_tokens=recovered["total"],
            new_calls=d["usage"]["calls"] - len(recovered["rows"]),
            new_tokens=d["usage"]["tokens"] - recovered["total"],
            first_seconds=round(old_times["generate_end"] - old_times["generate"], 1),
        )
        audit = inspect(root, plan["conditions"][arm], plan)
        counts = audit["counts"]
        assert (
            not d["token_gap"]
            and d["terminal"]["tokens"]
            == counts["input"] + counts["output"]
            <= plan["remaining_each"]
        )
        results[arm] = dict(
            d, trace=audit, generation_seconds=round(times["generate_end"] - times["generate"], 1)
        )
        print(arm, d["official"], d["terminal"]["termination"], d["terminal"]["tree"][:7], counts)
    write(ART / "online-audit.json", results)


if __name__ == "__main__":
    main()
