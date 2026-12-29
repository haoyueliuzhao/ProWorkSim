"""Close G3 by task, without treating two seeds as independent tasks."""

from collections import Counter, defaultdict
from statistics import mean
import json
import random
from feedback_v372 import evidence_chains, OUT, read, r


def paired(rows, names):
    table = defaultdict(dict)
    for x in rows:
        arm, seed = x["arm"].split("-")
        if not x["unknown"]:
            table[x["task"], seed][arm] = int(x["correct"])
    results = {}
    for contrast in names:
        a, b = contrast.split("-")
        pairs = defaultdict(list)
        for (task, seed), v in table.items():
            if a in v and b in v:
                pairs[task].append(v[a] - v[b])
        clusters = [mean(x) for x in pairs.values() if len(x) == 2]
        if not clusters:
            continue
        rng = random.Random(372)
        dist = sorted(mean(rng.choices(clusters, k=len(clusters))) for _ in range(4000))
        results[contrast] = dict(
            complete_tasks=len(clusters),
            delta=mean(clusters),
            task_bootstrap95=[dist[99], dist[3899]],
            mixed_sign=sum(set(x) == {-1, 1} for x in pairs.values()),
            positive_both=sum(x == [1, 1] for x in pairs.values()),
            negative_both=sum(x == [-1, -1] for x in pairs.values()),
        )
    return results


def measure(root, plan):
    runs = read(root / "results.json")
    assert [[r["task"], r["arm"]] for r in runs] == plan["jobs"]
    counts = defaultdict(Counter)
    quality = read(OUT / "quality.json")
    with (root / "advice-trace.jsonl").open("w") as fp:
        for x in runs:
            arm = x["arm"]
            group = arm.split("-")[0]
            stats = counts[group]
            stats["attempts"] += 1
            stats["unknown"] += int(x["unknown"])
            d = root / "generation" / arm / x["task"]
            events = read(d / "timeline.json") or []
            requests = {}
            for path in d.glob("calls/*/*/response.json"):
                resp = read(path)
                if not resp:
                    continue
                who = path.parents[1].name
                usage = resp["usage"]
                stats["tokens"] += usage["total_tokens"]
                stats["owner" if who == "A" else "osa" if who == "OSA" else "peer"] += usage[
                    "total_tokens"
                ]
                if who == "OSA":
                    state = json.loads(
                        read(path.with_name("request.json"))["messages"][1]["content"]
                    )
                    requests[resp["id"]] = [v["id"] for v in state.get("experience", [])]
            if not x["unknown"]:
                stats.update(
                    code=int(x["code"]), submitted=int(x["submitted"]), correct=int(x["correct"])
                )
                stats["fail_tokens"] += x["tokens"] * int(not x["correct"])
            windows = [e for e in events if e["event_type"] == "decision_window"]
            for j, w in enumerate(windows):
                n = w["event_id"]
                stop = windows[j + 1]["event_id"] if j + 1 < len(windows) else len(events) + 1
                ids = w["experience_ids"]
                displays = []
                for e in events[n : stop - 1]:
                    if e["event_type"] == "partner_decision" and e["request"] in requests:
                        assert ids == requests[e["request"]]
                        if ids:
                            displays.append(e["event_id"])
                assert group.startswith("DP") or not ids
                detail = evidence_chains(events, w, stop, displays)
                detail.update(
                    task_id=x["task"],
                    arm=arm,
                    experience_id=w["matched_ids"],
                    matched=w["matched_ids"],
                    selected=ids,
                    displayed=ids if displays else [],
                    final_outcome=x.get("correct"),
                )
                fp.write(json.dumps(detail) + "\n")
                stats.update(
                    windows=1,
                    matched_windows=int(bool(w["matched_ids"])),
                    displayed_windows=int(bool(displays)),
                    unattributed_shown_items=len(ids) if displays else 0,
                )
            for dep in x.get("dependencies", []):
                stats.update(
                    peer_failure=1,
                    presented=int(bool(dep["presented"])),
                    subsequent_change=int(bool(dep["changed"])),
                    retest_pass=int(bool(dep["first_pass"])),
                    final_retest_pass=int(dep["final_check"] == "passed"),
                )
    for group, stats in counts.items():
        offline = 0
        if group.startswith("DP"):
            offline = quality[group[1:]]["tokens"]
            if group == "DP9":
                offline += read(OUT / "reflection-usage.json")["usage"]["total_tokens"]
        stats["known_offline_tokens"] = offline
        stats["online_per_success"] = (
            stats["tokens"] / stats["correct"] if stats["correct"] else None
        )
        stats["known_tokens_per_run"] = (stats["tokens"] + offline) / stats["attempts"]
        stats["known_tokens_per_distinct_task"] = (stats["tokens"] + offline) / len(plan["tasks"])
    r.write(
        root / "analysis.json",
        dict(
            arms=counts,
            contrasts=paired(runs, plan["contrasts"]),
            excluded="Astra reflector and blind review token usage unavailable. CPU retrieval not a model charge. Online input already includes advice. Any infrastructure unknown is retained; only complete pairs enter contrasts.",
            status="incomplete" if any(v["unknown"] for v in counts.values()) else "complete",
        ),
    )
