"""Read-only interim/final analysis. Never consume an unfinished score as a failure."""

from pathlib import Path
import sys, json
from collections import defaultdict, Counter
from statistics import mean

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from trace_v373 import exchanges, r


def state(events, term=None, paused=False):
    if term:
        if term.get("explicit_finish") and term.get("finished") and not term.get("empty_candidate"):
            return "SUBMITTED"
        if term.get("declined"):
            return "DECLINED"
        return "DELIVERY_BLOCKED"
    if paused:
        return "PAUSED"
    latest = next((e for e in reversed(events) if e["event_type"] == "delivery_state"), {})
    if latest.get("status") in ("CANDIDATE_READY", "VALIDATING", "VALIDATED", "VALIDATION_FAILED"):
        return "READY_TO_SUBMIT"
    return "RUNNING"


def tests(score, d, iid):
    if "fail_to_pass" in score:
        return {
            k: dict(n=score[k]["total"], missing=len(score[k]["missing"]))
            for k in ("fail_to_pass", "pass_to_pass")
        }
    reports = list(d.glob("logs/**/report.json"))
    if len(reports) != 1:
        return None
    parts = r.read(reports[0])[iid].get("tests_status") or {}
    return {
        k.lower(): dict(
            n=len(data.get("success", [])) + len(data.get("failure", [])),
            missing=len(data.get("failure", [])),
        )
        for k, data in parts.items()
        if k in ("FAIL_TO_PASS", "PASS_TO_PASS")
    }


def summarize(plan, root, output):
    output.mkdir(parents=True, exist_ok=True)
    result = defaultdict(Counter)
    panel = defaultdict(dict)
    info = []
    rows = []
    for iid, arm in plan["jobs"]:
        group, seed = arm.split("-")
        bench = "Verified" if iid in plan["verified"] else "ProV2"
        run = root / "generation" / arm / iid
        g = root / "scores" / arm / iid
        stats = result[bench + "/" + group]
        stats["planned"] += 1
        if not run.exists():
            continue
        stats["started"] += 1
        if not (run / "terminal.json").exists():
            continue
        term = r.read(run / "terminal.json")
        events = r.read(run / "timeline.json")
        delivered = state(events, term)
        stats[delivered] += 1
        stats["completed_tokens"] += term["tokens"]
        for x in exchanges(events):
            info.append(dict(task=iid, arm=arm, **x))
            stats["peer_objects"] += 1
            stats["repeated_objects"] += x["exact_repeat"]
            stats["linked_application"] += bool(x["used_event"])
        if not (g / "score.json").exists():
            continue
        score = r.read(g / "score.json")
        if type(score.get("resolved")) is not bool:
            continue
        passed = int(score["resolved"])
        correct = passed * int(delivered == "SUBMITTED")
        stats.update(scored=1, code=passed, correct=correct, scored_tokens=term["tokens"])
        panel[bench, iid, seed][group] = correct
        rows.append(
            dict(
                task=iid,
                arm=arm,
                benchmark=bench,
                code=passed,
                delivery=delivered,
                correct=correct,
                tests=tests(score, g, iid),
                tokens=term["tokens"],
                stop=term["termination"],
            )
        )
    for s in result.values():
        s["tokens_per_correct_scored"] = s["scored_tokens"] / s["correct"] if s["correct"] else None
        # These two rates require content adjudication; only report exact events automatically.
        s["complementary_rate"] = s["information_use_rate"] = None
    contrasts = {}
    for b in ["ProV2", "Verified"]:
        tasks = defaultdict(list)
        for (bench, iid, seed), x in panel.items():
            if bench == b and set(x) == set("SFD"):
                tasks[iid].append(x)
        complete = [xs for xs in tasks.values() if len(xs) == 2]
        contrasts[b] = dict(
            paired_triplets=sum(map(len, tasks.values())),
            two_seed_tasks=len(complete),
            average={
                a: mean(mean(x[a] for x in xs) for xs in complete) if complete else None
                for a in "SFD"
            },
        )
    report = dict(counts=dict(result), complete=contrasts, scored=rows)
    r.write(output / "information.json", info)
    r.write(output / "paired.json", report)
    print(json.dumps(contrasts))


if __name__ == "__main__":
    summarize(
        r.read(r.CODE / "artifacts/local-v374/protocol.json"),
        r.DATA / "runs/local-v374",
        r.DATA / "runs/v374-measure",
    )
