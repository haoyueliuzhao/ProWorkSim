"""Post-hoc diagnostics only. Read sealed v385r responses and independent grader traces."""

import json
from collections import Counter
from hashlib import sha256

from native_v385 import ART, r, read
from observe_v385 import trace
from proworksim_coding.evidence import runner_of

OUT = ART.parent / "local-v385r"
ROOT = r.DATA / "runs/local-v385r"


def examine(cfg, iid, arm):
    group = arm.split("-")[0]
    name = cfg["pro"][iid]["code"] + group
    d = ROOT / "generation" / arm / iid
    term = read(d / "terminal.json")
    score = read(ROOT / "scores" / arm / iid / "score.json")
    assert (
        sha256(read(d / "prediction.json")["model_patch"].encode()).hexdigest()
        == score["patch_sha256"]
    )
    ev = read(d / "timeline.json")
    data = trace(d, group)

    def events(tag):
        return [e for e in ev if e["event_type"] == tag]

    calls = {}
    totals = Counter()
    for path in sorted(d.glob("calls/*/*/response.json")):
        v = read(path)
        tokens = v["usage"]["total_tokens"]
        calls[v["id"]] = tokens
        totals[path.parent.parent.name] += tokens
    assert sum(totals.values()) == term["tokens"]
    last = next(
        x
        for x in reversed(events("artifact_checkpoint"))
        if x["actor"] == "A" and x["status"] in ("created", "applied")
    )
    assert last["project_version"] == term["tree"]
    later = [x for x in events("action") if x["actor"] == "A" and x["event_id"] > last["event_id"]]
    post = {uid for x in later for uid in x["requests"]}
    final = read(
        next(
            f
            for f in d.glob("calls/A/*/request.json")
            if read(f.with_name("response.json"))["id"] == later[-1]["requests"][-1]
        )
    )
    diagnostic = None
    if not score["resolved"]:
        folder = r.DATA / "runs/v385r-diagnosis" / name
        assert read(folder / "result.json") == score
        diagnostic = sha256((folder / "stdout").read_bytes()).hexdigest()
    findings = [
        {
            k: f[k]
            for k in (
                "ref",
                "event",
                "author",
                "assignment",
                "presented",
                "applied",
                "independent_start",
            )
        }
        for f in data["findings"]
        if f["kind"] == "send"
    ]
    receipts = []
    for x in events("terminal_test"):
        cmd = x["target_hint"]
        row = dict(
            event=x["event_id"], actor=x["actor"], status=x["status"], cases=x["collected_cases"]
        )
        if sha256(cmd.encode()).hexdigest() == x["input_hash"]:
            row["recognized"] = runner_of(cmd, None)
            row["strip_app_only"] = runner_of(cmd.removeprefix("cd /app && "), None)
        receipts.append(row)
    return dict(
        score=score,
        replay_stdout_sha256=diagnostic,
        submitted=term["finished"] and term["explicit_finish"] and not term["empty_candidate"],
        tokens=dict(totals),
        requests=len(calls),
        last_tree=term["tree"],
        last_edit=last["event_id"],
        owner_actions_after=len(later),
        owner_tokens_after=sum(calls[uid] for uid in post),
        final_tools=[t["function"]["name"] for t in final["tools"]],
        decisions=Counter(
            e["operation"] if e["status"] == "accepted" else "rejected"
            for e in events("partner_decision")
        ),
        assignments={
            k: dict(
                actions=len(v["actions"]),
                inspections=v["inspections"],
                results=v["results"],
                member=v["actor"],
                start=v["start"],
            )
            for k, v in data["assigned"].items()
        },
        reports=findings,
        probe=Counter(e["status"] for e in events("candidate_health")),
        check_results=Counter(e["status"] for e in events("check_result")),
        shell_tests=receipts,
        card_windows=sum(bool(e.get("experience_ids")) for e in events("decision_window")),
        windows=len(events("decision_window")),
    )


if __name__ == "__main__":
    cfg = read(OUT / "pilot.json")
    rows = {
        cfg["pro"][i]["code"] + "-" + a.split("-")[0]: examine(cfg, i, a) for i, a in cfg["jobs"]
    }
    print(json.dumps(rows, indent=2, ensure_ascii=False, sort_keys=True))
