"""G2 audit. Keep request, opportunity, work, adoption and resolution distinct."""

from inputs_v378 import PREV, ART, CACHE, read, fixed, digest, r
from results_v377 import collect
import re, json, random, statistics, math
from collections import Counter, defaultdict
from pathlib import Path

ROOT = r.DATA / "runs/local-v377g2"


def load():
    if not (CACHE / "readout.json").exists():
        fixed(CACHE / "readout.json", collect(read(PREV / "G2.json"), ROOT, detail=True))
    return read(CACHE / "readout.json")


def diagnose(p):
    log = "\n".join(f.read_text(errors="replace") for f in sorted(p.glob("*.tail")))
    types = [
        (
            "environment",
            r"resource temporarily unavailable|no such host|dial tcp|cannot allocate memory|killed by signal",
        ),
        ("go_build", r"\[build failed\]|\.go:\d+:\d+: "),
        ("go_failed", r"--- FAIL: Test"),
        ("js_reference", r"ReferenceError:"),
        ("py_load", r"E\s+(?:Name|Import|Type|Attribute)Error:"),
    ]
    cause = next((k for k, rx in types if re.search(rx, log, re.I)), "unknown")
    detail = next(
        (
            s.strip()
            for s in log.splitlines()
            if re.search(r"\.go:\d+:\d+: |--- FAIL: Test|ReferenceError:|E\s+\w+Error:", s)
        ),
        "",
    )
    return dict(cause=cause, detail=detail[:174], log_digest=digest(log))


def paired(rows, x, y):
    # Resample whole tasks, keeping both seeds together. Descriptive panel only.
    diffs = [(sum(t[x]) - sum(t[y])) / 2 for t in rows]
    rng = random.Random(378)
    means = sorted(sum(rng.choices(diffs, k=len(diffs))) / len(diffs) for _ in range(20000))
    return dict(
        lead=sum(v > 0 for v in diffs),
        trail=sum(v < 0 for v in diffs),
        tie=diffs.count(0),
        effect=statistics.mean(diffs),
        task_bootstrap_95=[means[499], means[19499]],
        seed_differences=[sum(t[x][j] - t[y][j] for t in rows) for j in (0, 1)],
    )


def main():
    plan = read(PREV / "G2.json")
    table = load()
    assert len(table["traces"]) == 180
    cards = {v["id"]: v for v in read(PREV / "libraries.json")["MA"]}
    labels = {iid: f"C{j:02d}" for j, iid in enumerate(plan["pro"], 1)}
    metrics = defaultdict(Counter)
    exposed = Counter()
    cited = []
    zero = []
    apps = []
    out = {}
    opening = {}
    decisions = []
    triggered = defaultdict(Counter)
    for t in table["traces"]:
        arm, seed = t["arm"].split("-")
        iid = t["iid"]
        label = labels[iid]
        k = (label, seed, arm)
        folder = ROOT / "generation" / t["arm"] / iid
        score = ROOT / "scores" / t["arm"] / iid
        events = read(folder / "timeline.json")
        stats = metrics[arm]
        actions = [e for e in events if e["event_type"] == "organization_result"]
        members = {e["actor"] for e in events if e["event_type"] == "action"}
        recruit = any(e.get("operation") == "ADD_MEMBER" for e in actions)
        ops = Counter(e.get("operation", e["status"]) for e in actions)
        stats.update(ops)
        stats["recruited"] += recruit
        stats["peer_executed"] += int(len(members) > 1)
        passed = int(t["official"] and t["submitted"])
        stats["wins_with_peer"] += passed * int(len(members) > 1)
        stats["agent_calls"] += sum(
            len(e.get("requests", [])) for e in events if e["event_type"] == "action"
        )
        stats["osa_tokens"] += sum(
            e["tokens"] for e in events if e["event_type"] == "partner_decision"
        )
        if read(score / "score.json")["parsed"] == 0:
            z = diagnose(score)
            zero.append(dict(cluster=label, arm=arm, seed=seed, **z))
        sends = [
            f
            for f in t["findings"]
            if f["kind"] == "send" and events[f["event"] - 1]["target"] == "A"
        ]
        stats["reports"] += len(sends)
        stats["presented"] += sum(bool(f["presented"]) for f in sends)
        stats["patches"] += sum(bool(events[f["event"] - 1].get("has_patch")) for f in sends)
        applied = [f for f in sends if f["applied"]]
        stats["applied"] += len(applied)
        stats["runs_applied"] += bool(applied)
        tree = read(folder / "terminal.json")["tree"]
        for f in applied:
            exact = tree == f["tree"]
            stats["exact_retained"] += exact
            apps.append(
                dict(
                    cluster=label,
                    arm=arm,
                    seed=seed,
                    source=f["author"],
                    ref=f["ref"],
                    send=f["event"],
                    visible=f["presented"],
                    apply=f["applied"],
                    same_tree=exact,
                    correct=passed,
                )
            )
        trace = t["decisions"]
        assert bool(trace) == (arm != "S")
        shown = set()
        if trace:
            req = {}
            for file in folder.glob("calls/OSA/*/response.json"):
                req[read(file)["id"]] = file.with_name("request.json")
            first = next(x for x in trace if x["decision"])
            raw = read(req[first["request"]])
            data = json.loads(raw["messages"][1]["content"])
            data.pop("experience", None)
            raw["messages"][1]["content"] = data
            opening[k] = digest(raw)
            stats["windows"] += len(actions)
            stats["requests"] += len(req)
            stats["invalid"] += sum(e["status"] == "invalid" for e in trace)
            # Each successful action or terminal rejection is one window. Retries counted separately.
            bywin = defaultdict(list)
            for d in trace:
                bywin[d["retrieval"]].append(d)
            for n, attempts in bywin.items():
                w = events[n - 1]
                real = [x for x in attempts if x["decision"]]
                ids = real[0]["displayed"] if real else []
                stats["matched_windows"] += bool(w["matched_ids"])
                if not ids:
                    continue
                assert arm == "D+A" and shown.isdisjoint(ids)
                shown.update(ids)
                exposed.update(ids)
                stats["shown_windows"] += 1
                stats["shown_cards"] += len(ids)
                last = real[-1]
                ok = last["status"] in ("activated", "kept")
                stats["activation_after_display"] += last["status"] == "activated"
                stats["keep_after_display"] += last["status"] == "kept"
                stats["linked_work_windows"] += bool(last["worker_actions"])
                stats["linked_evidence_windows"] += bool(last["evidence"])
                for cid in ids:
                    triggered[cards[cid]["trigger"]][last["action"] if ok else "unaccepted"] += 1
                if last["cited"]:
                    cited.append(
                        dict(
                            cluster=label,
                            seed=seed,
                            decision=last["decision"],
                            cited=last["cited"],
                            action=last["action"],
                            passed=passed,
                        )
                    )
                decisions.append(
                    dict(
                        cluster=label,
                        seed=seed,
                        window=n,
                        ids=ids,
                        action=last["action"],
                        status=last["status"],
                        decision=last["decision"],
                        linked_actions=last["worker_actions"],
                        evidence=last["evidence"],
                        tests=last["tests"],
                        artifacts=last["artifacts"],
                        cited=last["cited"],
                    )
                )
            stats["runs_shown"] += bool(shown)
        out[k] = dict(
            passed=passed,
            tokens=t["tokens"],
            submitted=t["submitted"],
            first=actions[0].get("operation", actions[0]["status"]) if actions else None,
            added=ops["ADD_MEMBER"],
            revised=ops["REVISE_ASSIGNMENT"],
            routes=ops["ROUTE"],
            sent=len(sends),
            applications=len(applied),
            cards=len(shown),
        )
    rows = []
    transition = Counter()
    unchanged = 0
    for iid, label in labels.items():
        row = dict(cluster=label, row=plan["rows"][label], repo=plan["pro"][iid]["repo"])
        for a in plan["arms"]:
            row[a] = [out[label, str(s), a]["passed"] for s in plan["seeds"]]
        for s in map(str, plan["seeds"]):
            x = out[label, s, "D+A"]
            y = out[label, s, "D0"]
            unchanged += int(opening[label, s, "D+A"] == opening[label, s, "D0"])
            transition[str(y["first"]) + " → " + str(x["first"])] += 1
            row[s] = {a: out[label, s, a] for a in plan["arms"]}
        rows.append(row)
    contrasts = {
        a + " vs " + b: paired(rows, a, b) for a, b in [("D+A", "D0"), ("D+A", "S"), ("D0", "S")]
    }
    report = dict(
        arms=table["arms"],
        pairs=table["contrasts"],
        contrasts=contrasts,
        metrics=metrics,
        matching_openings_except_cards=unchanged,
        first_action=transition,
        displayed=exposed,
        by_trigger=triggered,
        cited=cited,
        applications=apps,
        parser_review=zero,
        rows=rows,
    )
    fixed(ART / "G2-audit.json", report)
    fixed(CACHE / "trace-links.json", decisions)
    print(
        contrasts,
        dict(metrics),
        unchanged,
        transition,
        len(exposed),
        cited,
        Counter(v["cause"] for v in zero),
    )


if __name__ == "__main__":
    main()
