"""Read-only panel reconciliation. No inference, scoring or writes to the runtime."""

import csv
import hashlib
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

from observe_g2_v371 import ART, match, project, read, reachable
from proworksim_coding.closure import receipt

OUT = ART / "G2-audit"
ARMS = ("S", "D0", "DA", "D9")


def dump(name, data):
    (OUT / name).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def table(name, rows):
    with (OUT / name).open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(
            f, fieldnames=list(dict.fromkeys(k for row in rows for k in row)), lineterminator="\n"
        )
        w.writeheader()
        w.writerows(rows)


def source(path):
    return (
        path.startswith(("django/", "sympy/"))
        and path.endswith(".py")
        and "/tests/" not in path
        and not Path(path).name.startswith("test_")
    )


def first(seq):
    return next(iter(seq), None)


def sig(arg):
    return hashlib.sha256(json.dumps(arg, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def audit(root):
    OUT.mkdir(exist_ok=True)
    results = read(root / "results.json")
    assert (
        [[r["task"], r["arm"]] for r in results]
        == read(ART / "sequence.json")["order_g2"]
        == read(ART / "g2.json")["jobs"]
    )
    check = read(root / "feedback/summary.json")
    books = {
        arm: project(read(ART / "G1" / f"{name}-frozen.json"), "G1")
        for arm, name in [("DA", "astra"), ("D9", "9b")]
    }
    by = {g: Counter() for g in ARMS}
    taskdata = defaultdict(dict)
    windows = []
    records = []
    linked = []
    cards = defaultdict(Counter)
    for row in results:
        iid, arm = row["task"], row["arm"]
        g = arm.split("-")[0]
        d = root / "generation" / arm / iid
        scores = root / "scores" / arm / iid
        term = read(d / "terminal.json")
        registry = read(d / "organization.json")["registry"]
        ev = read(d / "timeline.json")
        assert not row["unknown"] and row["code"] == read(scores / "score.json")["resolved"]
        assert term["finished"] == row["submitted"] and row["correct"] == (
            row["code"] and row["submitted"]
        )
        cnt = Counter()
        cnt.update(
            code=int(row["code"]),
            submitted=int(row["submitted"]),
            correct=int(row["correct"]),
            near_cap=int(row["tokens"] >= 4500000),
        )
        report = first(scores.rglob("report.json"))
        failures = {}
        if report:
            test = read(report)[iid]["tests_status"]
            failures = {k: v["failure"] for k, v in test.items() if v["failure"]}
        else:
            assert term["empty_candidate"]
        fail = bool(failures.get("FAIL_TO_PASS"))
        reg = bool(failures.get("PASS_TO_PASS"))
        group = (
            "pass"
            if row["code"]
            else (
                "both"
                if fail and reg
                else "target"
                if fail
                else "regression"
                if reg
                else "empty_or_other"
            )
        )
        cnt[group] += 1
        base = ev[0]["project_version"]
        assert base == next(
            r["base_tree"] for r in read(ART / "panel.json")["rows"] if r["instance_id"] == iid
        )
        owner = [e for e in ev if e["actor"] == "A"]
        edits = [
            e["event_id"]
            for e in owner
            if e["event_type"] == "artifact_checkpoint"
            and any(source(p) for p in e.get("paths", []))
        ]
        users = {e["actor"] for e in ev if e["event_type"] == "action"}
        cnt["solo_actual"] = int(users == {"A"})
        cnt["executors"] = len(users)
        cnt["source_transitions"] = len(edits)

        def src(item):
            return {k: v for k, v in item.items() if source(k)}

        final = src(registry["current_files"].get("A", {}))
        versions = [
            (v["created"], src(v["files"]))
            for k, v in registry["items"].items()
            if k.startswith("V") and v["author"] == "A"
        ]
        final_first = min([n for n, v in versions if final and v == final], default=None)
        osa = {}
        owner_actions = {}
        read_receipts = set()
        first_q = None
        for p in d.glob("calls/*/*/response.json"):
            a = p.parents[1].name
            z = read(p)
            u = z["usage"]
            req = read(p.with_name("request.json"))
            assert (
                req["seed"] == 37101
                and u["prompt_tokens"] + u["completion_tokens"] == u["total_tokens"]
            )
            kind = "osa" if a == "OSA" else "owner" if a == "A" else "peer"
            cnt.update(
                {
                    "tokens": u["total_tokens"],
                    kind: u["total_tokens"],
                    kind + "_requests": 1,
                    "inputs": u["prompt_tokens"],
                    "outputs": u["completion_tokens"],
                    "requests": 1,
                }
            )
            if z["choices"][0]["finish_reason"] == "length":
                cnt["length"] += 1
            if req.get("tools") and a != "OSA":
                for call in z["choices"][0]["message"].get("tool_calls") or []:
                    fn = call["function"]
                    if fn["name"] != "public_test":
                        continue
                    try:
                        args = json.loads(fn["arguments"])
                    except (TypeError, ValueError):
                        continue
                    if not isinstance(args, dict):
                        continue
                    if args.get("mode") == "compare":
                        cnt["compare_requested"] += 1
                        target = str(args.get("target", ""))
                        cnt["compare_test_file"] += int(
                            target.endswith(".py") and Path(target).name.startswith("test_")
                        )
                        cnt["compare_intent"] += int(bool(args.get("requirement")))
            if a == "OSA":
                state = json.loads(req["messages"][1]["content"])
                view = state["progress_view"]
                tags = view["signals"]
                advice = state.get("experience", [])
                assert advice == match(books.get(g, []), tags)
                osa[z["id"]] = (state, sig(req))
                if advice:
                    cnt["osa_exposed_calls"] += 1
            elif a == "A" and req.get("tools"):
                finalmsg = req["messages"][-1]["content"]
                state = json.loads(finalmsg.split("\n", 3)[2])
                read_receipts.update(h["event"] for h in state.get("handoffs", []))
                calls = z["choices"][0]["message"].get("tool_calls") or []
                for tool in calls:
                    f = tool["function"]
                    if f["name"] not in ("terminal", "file_editor", "public_test"):
                        continue
                    try:
                        args = json.loads(f["arguments"])
                    except (ValueError, TypeError):
                        continue
                    if not isinstance(args, dict):
                        continue
                    owner_actions[z["id"]] = sig(
                        [
                            f["name"],
                            {
                                k: v
                                for k, v in args.items()
                                if k not in ("summary", "security_risk", "thought")
                            },
                        ]
                    )
                    break
        assert (
            cnt["tokens"] == row["tokens"] == term["tokens"]
            and cnt["tokens"] == cnt["owner"] + cnt["peer"] + cnt["osa"]
        )
        cnt["unsuccessful_cost"] = 0 if row["correct"] else cnt["tokens"]
        cnt["successful_cost"] = cnt["tokens"] - cnt["unsuccessful_cost"]
        win = []
        seen = set()
        prior = None
        lastblock = None
        calls_by_window = defaultdict(list)
        for e in ev:
            if e["event_type"] == "partner_decision":
                calls_by_window[e["source_event"]].append(e)
        assert len(osa) == sum(map(len, calls_by_window.values()))
        for n, ds in calls_by_window.items():
            e = ev[n - 1]
            chosen = next((z for z in ds if z["status"] == "accepted"), None)
            state, h = osa[ds[0]["request"]]
            if first_q is None:
                first_q = h
            keys = e["experience_ids"]
            triggers = state["progress_view"]["signals"]
            for z in ds:
                assert keys == [a["id"] for a in osa[z["request"]][0].get("experience", [])]
            op = chosen["operation"] if chosen else "REJECTED"
            text = json.dumps(chosen["arguments"]) if chosen else ""
            blocks = [
                v["blocked"] for v in state["progress_view"]["active"].values() if v["blocked"]
            ]
            causes = [ev[x - 1]["status"] for x in blocks]
            if "new_candidate" in triggers:
                cnt["candidate_signals"] += 1
                cnt["non_source_candidates"] += int(
                    not any(
                        v["tree"] == state["owner_tree"] and src(v["files"])
                        for v in registry["items"].values()
                    )
                )
            if "astra-T01" in keys:
                cnt["t01_no_prior_revert"] += int(
                    not any(
                        z["event_id"] < n
                        and z["event_type"] == "artifact_checkpoint"
                        and z["status"] == "reverted"
                        for z in owner
                    )
                )
                cnt["t01_base"] += int(state["owner_tree"] == base)
            if "unreturned" in triggers:
                cnt["gap_signals"] += 1
                cnt["gap_no_closed_unreturned"] += int(
                    not any(
                        z["event_type"] == "assignment_result" and z["status"] == "unreturned"
                        for z in ev[: n - 1]
                    )
                )
            if chosen:
                a = chosen["arguments"]
                jobs = (
                    a.get("assignments", [])
                    if op == "ADD_MEMBER"
                    else [a]
                    if op == "REVISE_ASSIGNMENT"
                    else []
                )
                for job in jobs:
                    cnt["job_" + job["job"]] += 1
                if op == "FOCUS_OWNER":
                    cnt["focus_" + a["focus"]] += 1
            same = bool(keys and keys == prior)
            cnt["repeat_set"] += int(same)
            cnt["blocked_window"] += int("blocked" in triggers)
            cnt["blocked_repeat"] += int(
                "blocked" in triggers and bool(blocks) and blocks == lastblock
            )
            cnt["invalid_target_window"] += int("invalid_target" in causes)
            lastblock = blocks
            prior = keys
            cnt["exposed_window"] += int(bool(keys))
            cnt["op_" + op] += 1
            cnt["decisions"] += 1
            cnt["invalid_attempts"] += sum(x["status"] == "invalid" for x in ds)
            cnt["after_source_final"] += int(bool(keys and final_first and n > final_first))
            cnt["advice_id_mentioned"] += int(any(k in text for k in keys))
            for item in books.get(g, []):
                c = cards[item["id"]]
                c["matching_windows"] += int(item["trigger"] in triggers)
                c["presented_windows"] += int(item["id"] in keys)
                c["covered_tasks"] += int(item["id"] in keys and item["id"] not in seen)
            seen.update(keys)
            w = dict(
                task=iid,
                arm=g,
                window=n,
                signals="|".join(triggers),
                blocker_ids="|".join(map(str, blocks)),
                blocker_status="|".join(causes),
                lessons="|".join(keys),
                repeat=int(same),
                operation=op,
                attempts=len(ds),
                decision=chosen["event_id"] if chosen else None,
            )
            windows.append(w)
            win.append(w)
        first_exp = first(w["window"] for w in win if w["lessons"])
        actions = []
        for e in ev:
            k = e["event_type"]
            m = e["actor"]
            n = e["event_id"]
            if k == "action" and m == "A":
                actions.extend((n, owner_actions[x]) for x in e["requests"] if x in owner_actions)
            if k == "execution_incident":
                cnt["incident_" + e["status"]] += 1
            if k == "public_test_arguments":
                cnt["testargs_" + e["status"]] += 1
            if k in ("check_result", "artifact_review"):
                x = e.get("result", e)
                cnt["check_" + e["status"]] += 1
                cr = receipt(e, base)
                if cr:
                    cnt["measured"] += 1
                    cnt["signal_" + cr["signal"]] += 1
                    cnt["intent"] += int(bool(cr.get("intended_requirement")))
                    cnt["probe"] += int(bool(cr.get("probe_blob")))
            if k == "assignment_result":
                cnt["work"] += 1
                cnt["end_" + e["status"]] += 1
                if e["reason"] == "reassigned":
                    cnt["reassigned"] += 1
                    cnt["reassigned_no_return"] += int(e["status"] == "unreturned")
            if k in ("assignment_result", "work_paused") and e.get("handoff"):
                cnt["receipts"] += 1
                cnt["counted_receipts"] += int(bool(e["handoff"]["receipts"]))
                cnt["shown_receipts"] += int(n in read_receipts)
                if n not in read_receipts:
                    cnt["missed_with_later_A"] += int(
                        any(
                            a["event_id"] > n and a["event_type"] == "context_presented"
                            for a in owner
                        )
                    )
            if k == "send" and e["target"] == "A" and m != "A":
                v = registry["receipts"][e["finding"]]
                if e["mode"] in ("explicit", "automatic_finish"):
                    cnt["reports"] += 1
                    cnt["reports_seen"] += int(bool(v["seen"]))
                    cnt["reports_with_checks"] += int(
                        bool(e.get("provenance", {}).get("observed_checks"))
                    )
                if v["applied"]:
                    cnt["applied"] += 1
                    files = src(registry["items"][v["artifact"]]["files"])
                    retained = bool(files and files.items() <= final.items())
                    returning = bool(
                        files
                        and any(j < n and files.items() <= other.items() for j, other in versions)
                    )
                    cnt["applied_source"] += int(bool(files))
                    cnt["retained_source"] += int(retained)
                    cnt["new_retained_source"] += int(retained and not returning)
                    linked.append(
                        dict(
                            task=iid,
                            arm=g,
                            finding=e["finding"],
                            author=m,
                            posted=n,
                            applied=v["applied"],
                            source=bool(files),
                            retained=retained,
                            prior_owner=returning,
                            correct=row["correct"],
                        )
                    )
        assert len(read_receipts) <= cnt["receipts"]
        cnt["first_osa_solo"] = int(bool(win and win[0]["operation"] == "KEEP"))
        cnt["setup_or_missing"] = int(
            bool(cnt["incident_dependency"] or cnt["incident_test_setup"])
        )
        cnt["has_test_path_edit"] = int(
            any(
                e["event_type"] == "artifact_checkpoint"
                and any(
                    Path(q).name.startswith("test_") and q.endswith(".py")
                    for q in e.get("paths", [])
                )
                for e in ev
            )
        )
        cnt["peer_failure"] = len(row["dependencies"])
        for dep in row["dependencies"]:
            for k in ["presented", "changed", "first_pass"]:
                cnt["dep_" + k] += int(bool(dep[k]))
            cnt["dep_final_pass"] += int(dep["final_check"] == "passed")
        cnt["with_application"] = int(bool(cnt["applied"]))
        cnt["with_report"] = int(bool(cnt["reports"]))
        cnt["with_direct_evidence"] = int(bool(cnt["signal_failed_to_passed"]))
        device = dict(
            task=iid,
            arm=g,
            code=int(row["code"]),
            submitted=int(row["submitted"]),
            correct=int(row["correct"]),
            failure_class=group,
            termination=term["termination"],
            first_advice=first_exp,
            first_source=first(edits),
            final_source_first=final_first,
            last_source=edits[-1] if edits else None,
            target_failures=len(failures.get("FAIL_TO_PASS", [])),
            regressions=len(failures.get("PASS_TO_PASS", [])),
        )
        device.update(cnt)
        device["first_peer_action"] = first(
            e["event_id"] for e in ev if e["event_type"] == "action" and e["actor"] != "A"
        )
        device["first_report_seen"] = first(
            e["event_id"]
            for e in owner
            if e["event_type"] == "presented"
            and ev[registry["receipts"][e["target"]]["sent"] - 1].get("mode")
            in ("explicit", "automatic_finish")
        )
        device["first_choice"] = win[0]["operation"] if win else ""
        device["first_target_failure"] = first(failures.get("FAIL_TO_PASS", []))
        device["first_regression"] = first(failures.get("PASS_TO_PASS", []))
        device["seconds"] = round(read(d / "arm.json")["seconds"], 1)
        taskdata[iid][g] = dict(
            data=device, actions=actions, opening=first_q, op=win[0]["operation"] if win else None
        )
        records.append(device)
        by[g].update(cnt)
    pairs = []
    for iid, block in taskdata.items():
        for g in ("DA", "D9"):
            b = block["D0"]
            x = block[g]
            r = x["data"]
            ex = r["first_advice"]
            earlier = [v for n, v in x["actions"] if n < ex]
            ref = [v for n, v in b["actions"]]
            diff = first(j + 1 for j, (a, c) in enumerate(zip(earlier, ref)) if a != c)
            pairs.append(
                dict(
                    task=iid,
                    arm=g,
                    delta=r["correct"] - b["data"]["correct"],
                    token_delta=r["tokens"] - b["data"]["tokens"],
                    same_initial_request=x["opening"] == b["opening"],
                    base_opening=b["op"],
                    opening=x["op"],
                    first_exposure=ex,
                    pre_actions=len(earlier),
                    first_pre_difference=diff,
                    edited_before=bool(r["first_source"] and r["first_source"] < ex),
                    export_source_already_seen=bool(
                        r["final_source_first"] and r["final_source_first"] < ex
                    ),
                )
            )
    tests = []
    for g, h in [("D0", "S"), ("DA", "S"), ("D9", "S"), ("DA", "D0"), ("D9", "D0"), ("DA", "D9")]:
        changes = [z[g]["data"]["correct"] - z[h]["data"]["correct"] for z in taskdata.values()]
        a, b = changes.count(1), changes.count(-1)
        exact = min(1, 2 * sum(math.comb(a + b, k) for k in range(min(a, b) + 1)) / 2 ** (a + b))
        tests.append(dict(pair=g + "-" + h, wins=a, losses=b, ties=changes.count(0), exact_p=exact))
    for g in ARMS:
        for k in ["tokens", "code", "submitted", "correct"]:
            assert by[g][k] == check["groups"][g][k]
    review = []
    for g, items in books.items():
        possible = reachable(items)
        for item in items:
            key = item["id"]
            counts = cards[key]
            status = (
                "shown"
                if counts["presented_windows"]
                else "no_matching_signal"
                if not counts["matching_windows"]
                else "blocked_by_order"
                if key not in possible
                else "displaced_by_other_tags"
            )
            review.append(
                dict(
                    arm=g,
                    id=key,
                    trigger=item["trigger"],
                    stage=status,
                    **counts,
                    action=item["action"],
                    impact="unknown",
                )
            )
    table("lessons.csv", review)
    condensed = []
    for task, block in taskdata.items():
        line = {"task": task}
        for k in (
            "correct",
            "tokens",
            "submitted",
            "code",
            "first_choice",
            "first_advice",
            "first_source",
            "last_source",
            "first_peer_action",
            "first_report_seen",
            "failure_class",
        ):
            for g in ARMS:
                line[g + "_" + k] = block[g]["data"][k]
        condensed.append(line)
    table("tasks.csv", condensed)
    table("runs.csv", records)
    table("pairs.csv", pairs)
    table("windows.csv", windows)
    table("applications.csv", linked)
    table("comparisons.csv", tests)
    dump("summary.json", dict(groups=by, exposure=cards))
    print("runs", len(records), "windows", len(windows), "applications", len(linked))


if __name__ == "__main__":
    audit(Path(sys.argv[1]))
