"""Read-only audit of the Dec 30 cutoff, independent of the full-panel closing script."""

import csv
import re
import json
import sys
import hashlib
from pathlib import Path
from collections import Counter, defaultdict
from datetime import datetime, timezone, timedelta
from statistics import mean
from math import comb
from random import Random

CODE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(CODE / "src"))
from proworksim_coding.closure import receipt  # noqa: E402
from proworksim_coding.progress import dependencies  # noqa: E402
from proworksim_coding.pool import POLICY  # noqa: E402
from feedback_v372 import evidence_chains  # noqa: E402

ART = CODE / "artifacts/local-v372"
OUT = ART / "G3-pause"
OLD = ART.parent / "local-v371"
TZ = timezone(timedelta(hours=8))


def stamp(t):
    return datetime.fromtimestamp(t, TZ).isoformat(timespec="seconds")


def read(p):
    return json.loads(p.read_bytes())


def dump(path, data):
    (OUT / path).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def table(path, rows):
    cols = list(dict.fromkeys(k for row in rows for k in row))
    with (OUT / path).open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def aggregate(rows):
    stats = Counter()
    for row in rows:
        stats.update(
            {
                k: v
                for k, v in row.items()
                if type(v) is int
                and k not in ("seed", "first_exposure", "first_edit", "last_edit", "first_decision")
            }
        )
    stats["n"] = len(rows)
    return dict(stats)


def comparison(by, blocks, left, right):
    wins = losses = 0
    per_task = defaultdict(list)
    for b in blocks:
        diff = by[b][left]["correct"] - by[b][right]["correct"]
        wins += int(diff > 0)
        losses += int(diff < 0)
        per_task[b[0]].append(diff)
    both = [mean(xs) for xs in per_task.values() if len(xs) == 2]
    rng = Random(372)
    dist = sorted(mean(rng.choices(both, k=len(both))) for _ in range(4000)) if both else []
    n = wins + losses
    return dict(
        contrast=left + "-" + right,
        wins=wins,
        losses=losses,
        ties=len(blocks) - n,
        complete_tasks=len(both),
        delta=mean(both) if both else None,
        low=dist[99] if dist else None,
        high=dist[3899] if dist else None,
        positive_both=sum(x == 1 for x in both),
        negative_both=sum(x == -1 for x in both),
        flip=sum(set(xs) == {-1, 1} for xs in per_task.values()),
        one_seed_p=min(1, 2 * sum(comb(n, k) for k in range(min(wins, losses) + 1)) / 2**n)
        if all(len(v) == 1 for v in per_task.values())
        else None,
    )


def paths(d):
    patch = read(d / "prediction.json")["model_patch"]
    return {
        p
        for p in re.findall(r"^diff --git a/[^\n]+? b/(.+)$", patch, re.M)
        if p.startswith(("django/", "sympy/")) and p.endswith(".py") and "/tests/" not in p
    }


def audit(data):
    root = data / "local-v372g3"
    plan = read(ART / "g3.json")
    arms = plan["arms"]
    seeds = plan["seeds"]
    pause = (root / "PAUSE").stat().st_mtime
    log = [json.loads(s) for s in (root / "progress.jsonl").read_text().splitlines()]

    def index(event):
        return {(e["task"], e["arm"]): e for e in log if e["event"] == event}

    started = index("generate")
    ended = index("generate_end")
    assert all(e["time"] <= pause for e in started.values())
    assert len(started) == len(ended) and sum(e["event"] == "released" for e in log) == 5
    OUT.mkdir(exist_ok=True)
    manifest = []
    results = []
    windows = []
    apps = []
    prompts = defaultdict(Counter)
    book = {g: {e["id"]: e for e in read(ART / (g[1:] + "-revisions.json"))} for g in arms[2:]}
    origins = read(ART / "packets/index.json")
    by = defaultdict(dict)
    blocks = [(task, k) for k in seeds for task in plan["tasks"]]
    allcost = defaultdict(Counter)
    for task, arm in plan["jobs"]:
        group, seed = arm.split("-")
        seed = int(seed)
        folder = root / "generation" / arm / task
        score = root / "scores" / arm / task / "score.json"
        ident = dict(task=task, arm=group, seed=seed)
        m = dict(ident, state="not_started")
        manifest.append(m)
        if (task, arm) not in started:
            assert not folder.exists()
            continue
        start = started[task, arm]["time"]
        end = ended[task, arm]
        m.update(started=stamp(start), ended=stamp(end["time"]), rc=end["rc"])
        term = read(folder / "terminal.json") if (folder / "terminal.json").exists() else None
        counts = Counter()
        osa = {}
        for p in folder.glob("calls/*/*/response.json"):
            resp = read(p)
            u = resp["usage"]
            actor = p.parents[1].name
            counts.update(
                tokens=u["total_tokens"],
                inputs=u["prompt_tokens"],
                outputs=u["completion_tokens"],
                calls=1,
            )
            counts["osa" if actor == "OSA" else "owner" if actor == "A" else "peer"] += u[
                "total_tokens"
            ]
            req = read(p.with_name("request.json"))
            assert req["seed"] == seed
            msg = req["messages"]
            if actor == "OSA":
                assert msg[0]["content"].startswith(POLICY + "\n")
                state = json.loads(msg[1]["content"])
                osa[resp["id"]] = state
                for card in state.get("experience", []):
                    assert group in book and card["id"] in book[group]
                prompts["osa"][POLICY] += 1
            elif req.get("tools"):
                role = "solo" if group == "S" else "owner" if actor == "A" else "peer"
                header, common, _, guide = msg[-1]["content"].split("\n", 3)
                assert header == "CURRENT ORGANIZATION"
                prompts[role + "_header"][common] += 1
                prompts[role + "_guide"][guide] += 1
                for tool in req["tools"]:
                    f = tool["function"]
                    if f["name"] in ("finish", "decline", "public_test"):
                        prompts["tools"][f["name"] + " " + f["description"]] += 1
        assert counts["inputs"] + counts["outputs"] == counts["tokens"] <= plan["team_tokens"]
        m.update(tokens=counts["tokens"], calls=counts["calls"])
        if term and score.exists() and type(read(score)["resolved"]) is bool:
            assert term["tokens"] == counts["tokens"]
            m["state"] = "scored"
        elif (folder / "pause_at_boundary").is_file() and (folder / "boundary.json").is_file():
            logpath = root / (task + "-" + arm + "-generate.log")
            assert "saved clean quiescent boundary" in logpath.read_text() and not term
            snap = (folder / "boundary.json").read_bytes()
            ck = json.loads(snap)
            assert ck["timeline"]["task"]["instance_id"] == task
            assert plan["team_tokens"] - ck["remaining"] == counts["tokens"]
            assert all(
                x["candidate"]["tree"] == ck["timeline"]["current"][mem]
                for mem, x in ck["states"].items()
            )
            m.update(
                state="paused",
                remaining=ck["remaining"],
                members="|".join(ck["states"]),
                sha256=hashlib.sha256(snap).hexdigest(),
            )
        else:
            m["state"] = "technical_unknown"
            if (folder / "interruption.json").exists():
                m["reason"] = read(folder / "interruption.json")["error"]
        allcost[m["state"]].update(tokens=counts["tokens"], calls=counts["calls"])
        if m["state"] != "scored":
            continue
        events = read(folder / "timeline.json")
        code = int(read(score)["resolved"])
        submitted = int(term["finished"])
        correct = code * submitted
        failures = "pass"
        report = next(score.parent.rglob("report.json"), None)
        if not code:
            if report:
                checks = read(report)[task]["tests_status"]
                target = bool(checks["FAIL_TO_PASS"]["failure"])
                reg = bool(checks["PASS_TO_PASS"]["failure"])
                failures = (
                    "both"
                    if reg and target
                    else "regression"
                    if reg
                    else "target"
                    if target
                    else "other"
                )
            else:
                failures = "empty" if term["empty_candidate"] else "no_report"
        counts[failures] += 1
        counts.update(
            code=code,
            submitted=submitted,
            correct=correct,
            near_cap=int(counts["tokens"] >= 4500000),
            failed_tokens=counts["tokens"] * (1 - correct),
        )
        evs = [e for e in events if e["event_type"] == "decision_window"]
        ids = set()
        seen_origins = set()
        first_exp = None
        first_dec = None
        for j, w in enumerate(evs):
            n = w["event_id"]
            stop = evs[j + 1]["event_id"] if j + 1 < len(evs) else len(events) + 1
            decisions = [e for e in events[n : stop - 1] if e["event_type"] == "partner_decision"]
            displayed = []
            for e in decisions:
                state = osa[e["request"]]
                assert [v["id"] for v in state.get("experience", [])] == w["experience_ids"]
                if w["experience_ids"]:
                    displayed.append(e["event_id"])
            z = evidence_chains(events, w, stop, displayed)
            if first_dec is None:
                first_dec = z["osa_action"]
            counts.update(
                windows=1,
                matched=int(bool(w["matched_ids"])),
                shown=int(bool(displayed)),
                adjusted=int(z["organization_state_change"] == "activated"),
                rejected=int(z["organization_state_change"] == "rejected"),
            )
            if displayed:
                if first_exp is None:
                    first_exp = n
                counts["shown_adjusted"] += int(z["organization_state_change"] == "activated")
                counts["shown_check"] += int(bool(z["verification_result"]))
                for id_ in w["experience_ids"]:
                    ids.add(id_)
                    seen_origins.add(Path(origins[book[group][id_]["packet"]]["run"]).name)
            windows.append(
                dict(
                    ident,
                    window=n,
                    matched="|".join(w["matched_ids"]),
                    shown="|".join(w["experience_ids"]) if displayed else "",
                    response_events="|".join(map(str, displayed)),
                    action=z["osa_action"],
                    outcome=z["organization_state_change"],
                    work_actions=len(z["member_action"]),
                    check_events="|".join(map(str, z["new_evidence_id"])),
                    impact="unknown",
                )
            )
        counts.update(
            exposed=int(bool(ids)),
            shown_items=len(ids),
            single=int(len({e["actor"] for e in events if e["event_type"] == "action"}) == 1),
        )
        changes = []
        for e in events:
            typ = e["event_type"]
            if typ in ("check_result", "artifact_review"):
                rec = receipt(e, events[0]["project_version"])
                if rec:
                    counts["signal_" + rec["signal"]] += 1
            if typ == "artifact_checkpoint" and e["actor"] == "A":
                if e["status"] == "applied":
                    counts["applied"] += 1
                if e["status"] == "created" and any(
                    s.startswith(("django/", "sympy/")) and "/tests/" not in s and s.endswith(".py")
                    for s in e.get("paths", [])
                ):
                    changes.append(e["event_id"])
            if typ == "assignment_result" and e.get("reason") == "reassigned":
                counts.update(reassigned=1, unreturned=int(e["status"] == "unreturned"))
            if (
                typ == "send"
                and e.get("target") == "A"
                and e.get("mode") in ("explicit", "automatic_finish")
            ):
                counts["reports"] += 1
        if first_exp:
            counts["advice_after_edit"] = int(bool(changes and first_exp > changes[0]))
            counts["advice_after_last_edit"] = int(bool(changes and first_exp > changes[-1]))
        for dep in dependencies(events, events[0]["project_version"], term["tree"]):
            counts.update(
                failures_by_peer=1,
                presented=int(bool(dep["presented"])),
                changed=int(bool(dep["changed"])),
                passed_later=int(bool(dep["first_pass"])),
                passed_final=int(dep["final_check"] == "passed"),
            )
        dev = dict(
            ident,
            termination=term["termination"],
            failure=failures,
            first_decision=first_dec,
            first_exposure=first_exp,
            first_edit=changes[0] if changes else None,
            last_edit=changes[-1] if changes else None,
            cards="|".join(sorted(ids)),
            sources="|".join(sorted(seen_origins)),
            **counts,
        )
        results.append(dev)
        by[task, seed][group] = dev
    complete = [b for b in blocks if len(by[b]) == len(arms)]
    two = [b for b in complete if all(len(by[b[0], k]) == len(arms) for k in seeds)]
    sets = {
        "paired": complete,
        "two_seeds": two,
        **{str(k): [b for b in complete if b[1] == k] for k in seeds},
    }
    summary = dict(
        cutoff=stamp(pause),
        last=stamp(log[-1]["time"]),
        status=Counter(m["state"] for m in manifest),
        cost=allcost,
        scored={g: aggregate([v for v in results if v["arm"] == g]) for g in arms},
    )
    compare = []
    for name, keys in sets.items():
        summary[name] = {g: aggregate([by[b][g] for b in keys]) for g in arms}
        compare.extend(
            dict(sample=name, **comparison(by, keys, *c.split("-"))) for c in plan["contrasts"]
        )
    for v in results:
        v.update(
            common=int((v["task"], v["seed"]) in complete),
            balanced=int((v["task"], v["seed"]) in two),
        )
    for task, seed in blocks:
        line = dict(task=task, seed=seed)
        for group in arms:
            item = by[task, seed].get(group)
            line[group] = (
                item["correct"]
                if item
                else next(
                    m["state"]
                    for m in manifest
                    if (m["task"], m["seed"], m["arm"]) == (task, seed, group)
                )
            )
        apps.append(line)
    table("manifest.csv", manifest)
    table("scores.csv", results)
    table("paired.csv", apps)
    table("comparisons.csv", compare)
    table("windows.csv", windows)
    dump("summary.json", summary)
    dump("prompts.json", prompts)
    print(summary["status"], summary["cost"], len(complete), len(two))


def transfer(data):
    """Post hoc diagnostic. Only user-visible issue titles and unassisted generated diffs."""
    old_groups = read(OLD / "sequence.json")["groups"]
    src = old_groups["G2"]
    rows = list(csv.DictReader((OUT / "scores.csv").open(encoding="utf-8-sig")))
    idx = {(r["task"], r["arm"], r["seed"]): r for r in rows}
    panels = {r["instance_id"]: r for r in read(OLD / "panel.json")["rows"]}

    def title(task):
        return (
            read(Path(panels[task]["configuration"]["path"]))["public_task"]["problem_statement"]
            .strip()
            .splitlines()[0]
        )

    def changes(root, task, seed):
        folder = data / root / "generation" / ("D0-" + seed) / task
        return set() if not (folder / "prediction.json").exists() else paths(folder)

    srcfiles = {t: changes("local-v371g2", t, "37101") for t in src}
    srcsets = {}
    sources = read(ART / "packets/index.json")
    for g in ("DP0", "DPA", "DP9"):
        srcsets[g] = {
            Path(sources[e["packet"]]["run"]).name for e in read(ART / (g[1:] + "-revisions.json"))
        }
    keys = sorted({(r["task"], r["seed"]) for r in rows if r["common"] == "1"})
    out = []
    for task, seed in keys:
        files = changes("local-v372g3", task, seed)
        same = {t for t, v in srcfiles.items() if files & v}
        entry = dict(
            task=task,
            seed=seed,
            title=title(task),
            balanced=idx[task, "S", seed]["balanced"],
            source_files="|".join(sorted(files)),
            overlap="|".join(sorted(same)),
            overlap_titles=" | ".join(title(t) for t in sorted(same)),
        )
        for g in ["S", "D0", "DP0", "DPA", "DP9"]:
            row = idx[task, g, seed]
            entry[g] = row["correct"]
            if g in srcsets:
                entry[g + "_active"] = "|".join(sorted(same & srcsets[g]))
                entry[g + "_shown"] = "|".join(sorted(same & set(row["sources"].split("|"))))
        out.append(entry)
    table("transfer.csv", out)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    audit(Path(sys.argv[1]))
    transfer(Path(sys.argv[1]))
