"""Read-only closeout for the user-stopped v335 panel. No solver, RPC or scorer calls."""

from collections import Counter
import csv
import json
from statistics import mean
from datetime import datetime
from hashlib import sha256

from audit_v335 import compare, track
from run_local_v335 import PLAN, WORK, ROOT, read, digest

OUT = ROOT / "artifacts/local-v335/stop-audit"
ARMS = "SKID"
STOP = WORK / "generation/PAUSE"


def save(name, rows):
    with (OUT / name).open("w", encoding="utf8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def error_kind(ep, call):
    """First failing check, per raw inference. A corrected response is still a call."""
    src = ep / "osa-api" / call["request"]
    spec = read(src / "http_request.raw")["tools"][0]["function"]["parameters"]
    x = read(src / "http_response.raw")["choices"][0]
    tc = x["message"].get("tool_calls") or []
    if x.get("finish_reason") in ("length", "content_filter"):
        return "truncated"
    if len(tc) != 1:
        return "call_count"
    fn = tc[0]["function"]
    if fn["name"] != "activate_organization":
        return "wrong_function"
    try:
        a = json.loads(fn["arguments"])
    except (TypeError, ValueError):
        return "json"
    if not isinstance(a, dict) or set(a) != set(spec["required"]):
        return "fields"
    if any(v not in spec["properties"][k]["enum"] for k, v in a.items()):
        return "enum"
    if a["choice"] in ("KEEP", "ABSTAIN"):
        return "unchanged_with_gain" if a["gain"] != "none" else "admissible"
    return "contradiction" if a["gain"] == "none" or a["capacity"] != "gap" else "admissible"


def actions(ep, end):
    xs = read(ep / "boundary.json")["outcomes"]
    stat = Counter()
    tests = []
    for i, x in enumerate(xs, 1):
        a = x.get("decision") or {}
        t = a.get("action")
        r = x.get("response") or {}
        v = r.get("result") or {}
        if not r.get("ok"):
            if r.get("ok") is False:
                stat["reject"] += 1
                if t == "replace_file":
                    stat["replace_reject"] += 1
            continue
        if t == "send_message":
            stat["messages"] += 1
            if (a.get("arguments") or {}).get("recipient") == "member_001":
                stat["to_signer"] += 1
        if t == "fix_patch":
            stat["published"] += 1
        if t == "integrate_patch":
            stat["merged"] += 1
            if x["worker_id"] == "member_001":
                stat["signer_merges"] += 1
        test = v.get("versioned_test") or {}
        if not test or t not in ("run_tests", "run_patch_review_tests"):
            continue
        stat["test_calls"] += 1
        source = test["source_reference"]
        final = source == end["source_reference"] and test["tree_hash"] == end["tree"]
        passed = test["execution_status"] == "PASSED" and bool(test["executed_case_count"])
        assert (source != end["source_reference"]) or final
        if final and passed:
            stat["same_pass"] += 1
        if not test["executed_case_count"]:
            stat["zero"] += 1
        diag = test["diagnostic"] or {}
        tests.append(
            dict(
                step=i,
                actor=x["worker_id"],
                object=source["object_id"],
                version=source["version_id"],
                final=final,
                checked=passed,
                status=test["execution_status"],
                reported_cases=test["executed_case_count"],
                diagnostic=diag.get("state"),
                runner_count=(diag.get("counts") or {}).get("tests_run"),
                workspace_material=test["evidence_binding"]["test_material"],
                selected="|".join(test["selected_files"]),
            )
        )
    return dict(
        steps=len(xs),
        **{
            k: stat[k]
            for k in "reject replace_reject messages to_signer published merged signer_merges test_calls same_pass zero".split()
        },
    ), tests


def decisions(ep, calls, task):
    dc = read(ep / "result.json")["decisions"]
    raw = [x for x in calls if x["role"] == "osa"]
    rows = []
    offset = 0
    for d in dc:
        n = d["attempts"]
        req = raw[offset : offset + n]
        offset += n
        assert len(req) == n and sum(x["total_tokens"] for x in req) == d["tokens"]
        ops = d["completed"]
        first = read(ep / "osa-api" / req[0]["request"] / "http_request.raw")
        body = json.loads(first["messages"][-1]["content"])
        state = body["decision_state"]
        offers = [op for option in body["choices"].values() for op in option["operations"]]
        candidate = state["project_state"]["repair_status"]
        findings = state["independent_evidence"]["findings"]
        rows.append(
            dict(
                task=task,
                step=d["opportunity"],
                status=d["status"],
                calls=n,
                offer_count=len(body["choices"]),
                dimensions_offered="|".join(sorted({o["dimension"] for o in offers})),
                operations_offered="|".join(sorted({o["operation"] for o in offers})),
                findings=len(findings),
                receipt_supported=sum(bool(f["support"]) for f in findings),
                needs_repair=candidate["needs_repair"],
                offered_repair="|".join(
                    sorted({o["member"] for o in offers if o.get("role") == "repair_candidate"})
                ),
                offered_release=any(o.get("role") == "release_candidate" for o in offers),
                offered_check=any(o.get("role") == "check_publication" for o in offers),
                gain=(d["comparison"][-1] or {}).get("gain"),
                gap=(d["comparison"][-1] or {}).get("gap"),
                tokens=d["tokens"],
                seconds=round(sum(x["seconds"] for x in req), 3),
                operations="|".join(o["operation"] for o in ops),
                dimensions="|".join(sorted(set(o["dimension"] for o in ops))),
                roles="|".join(o.get("role", "") for o in ops),
                members="|".join(sorted({o.get("member", "") for o in ops})),
                diagnoses="|".join(error_kind(ep, x) for x in req),
            )
        )
    assert len(raw) == offset
    return rows


def sum_group(rows):
    groups = {}
    for arm in ARMS:
        g = [x for x in rows if x["arm"] == arm]
        if not g:
            continue
        r = {
            k: sum(x[k] for x in g)
            for k in [
                "code",
                "tokens",
                "input",
                "output",
                "reasoning",
                "requests",
                "osa_tokens",
                "opening_tokens",
                "osa_seconds",
            ]
        }
        if arm != "S":
            r.update(
                {
                    k: sum(x[k] for x in g)
                    for k in [
                        "signed",
                        "delivery",
                        "reject",
                        "messages",
                        "published",
                        "merged",
                        "signer_merges",
                        "test_calls",
                        "same_pass",
                        "zero",
                    ]
                }
            )
            r["any_final_pass"] = sum(bool(x["same_pass"]) for x in g)
            r["false_among_final_pass"] = sum(bool(x["same_pass"]) and not x["code"] for x in g)
        r.update(
            n=len(g),
            minutes=round(mean(x["minutes"] for x in g), 2),
            per_pass=r["tokens"] / r["code"] if r["code"] else None,
        )
        groups[arm] = r
    return groups


def paired(rows):
    index = {(x["task"], x["arm"]): x for x in rows}
    diffs = {}
    for a, b in ("DS", "DI", "DK", "IK", "IS", "KS"):
        for key in ("code",) if b == "S" else ("code", "delivery"):
            diffs[f"{a}-{b}/{key}"] = compare(
                [int(x[key]) - int(index[x["task"], b][key]) for x in rows if x["arm"] == a]
            )
    return diffs


def diagnostics(out):
    joins, limits = [], []
    rejects = Counter()
    corrections = Counter()
    error_values = Counter()
    for x in out:
        if x["arm"] == "S":
            continue
        ep = WORK / x["path"] / "episode"
        journal = ep / "actor/case-commands.jsonl"
        for entry in map(json.loads, journal.read_text().splitlines() if journal.exists() else []):
            if entry.get("error"):
                root = ep / "public-test-rpc" / ("test-%04d" % entry["call"])
                req = root / "request.json"
                limits.append(
                    dict(
                        seed=x["seed"],
                        arm=x["arm"],
                        task=x["task"],
                        call=entry["call"],
                        member=entry["member"],
                        records=entry["records"],
                        error=entry["error"],
                        kind=read(req)["public_test_selection"]["kind"],
                        seconds=round(
                            (root / "response.json").stat().st_mtime - req.stat().st_mtime, 1
                        ),
                    )
                )
        if x["arm"] != "D" or x["classification"] != "scored":
            continue
        acts = read(ep / "boundary.json")["outcomes"]
        calls = read(ep.parent / "local-calls.json")
        for event in acts:
            r = event.get("response") or {}
            if r.get("ok") is False:
                code = ((r.get("error") or {}).get("rejection") or {}).get("code")
                rejects[str((event.get("decision") or {}).get("action")) + "/" + str(code)] += 1
        for c in calls:
            if c["role"] != "osa":
                continue
            d = ep / "osa-api" / c["request"]
            w = read(d / "http_request.raw")
            repair = json.loads(w["messages"][-1]["content"]).get("repair")
            if repair:
                corrections[repair.get("problem")] += 1
            if error_kind(ep, c) == "enum":
                reply = read(d / "http_response.raw")["choices"][0]["message"]["tool_calls"][0]
                props = w["tools"][0]["function"]["parameters"]["properties"]
                for k, v in json.loads(reply["function"]["arguments"]).items():
                    if v not in props[k]["enum"]:
                        error_values[k] += 1
        for dec in read(ep / "result.json")["decisions"]:
            for op in dec["completed"]:
                if op["operation"] != "JOIN":
                    continue
                m = op["member"]
                member = [a for a in acts[dec["opportunity"] :] if a["worker_id"] == m]
                accepted = Counter(
                    (a.get("decision") or {}).get("action")
                    for a in member
                    if (a.get("response") or {}).get("ok")
                )
                joins.append(
                    dict(
                        task=x["task"],
                        step=dec["opportunity"],
                        member=m,
                        assigned="|".join(
                            o["role"]
                            for o in dec["completed"]
                            if o.get("role") and o.get("member") == m
                        ),
                        opportunities=len(member),
                        model_tokens=sum(c["total_tokens"] for c in calls if c["member"] == m),
                        accepted_actions=json.dumps(accepted, sort_keys=True),
                    )
                )
    return dict(
        joins=joins,
        observer_limits=limits,
        rejections=rejects,
        correction_feedback=corrections,
        invalid_enum_fields=error_values,
    )


def main():
    plan = read(PLAN)
    cutoff = STOP.stat().st_mtime
    events = [json.loads(x) for x in (WORK / "events.jsonl").read_text().splitlines()]
    assert events[-1]["event"] == "finished"
    out = []
    checks = []
    links = []
    dec = []
    openings = []
    for seed, ids in [(318, plan["primary"]), (319, plan["secondary"])]:
        managed = WORK / ("generation" if seed == 318 else "generation-319")
        for task in ids:
            seedfile = managed / "openings/Q" / task / "seed.json"
            opening = read(seedfile)
            op = read(seedfile.with_name("local-calls.json"))
            assert sum(x["total_tokens"] for x in op) == opening["tokens"]
            openings.append(
                dict(
                    task=task,
                    seed=seed,
                    status=opening["status"],
                    size=len(opening["graph"]["members"]),
                    shared_hash=digest(seedfile),
                    errors=" | ".join(e.splitlines()[0][:90] for e in opening["errors"]),
                )
            )
            for a in ARMS:
                root = (
                    (WORK / f"generation-native-{seed}" if a == "S" else managed)
                    / ("Q-" + a)
                    / task
                )
                ep = root / "episode"
                if a in "ID":
                    assert read(root / "opening.json") == opening
                if a != "S":
                    assert read(ep / "actor/cleanup.json")["owned_actor_removed"]
                else:
                    assert read(root / "status.json") == "candidate_locked"
                status = read(root / "generation-status.json")
                calls = read(root / "local-calls.json")
                logical = calls + (op if a in "ID" else [])
                assert all(c["started"] <= cutoff for c in logical)
                tokens = sum(x["total_tokens"] for x in logical)
                assert tokens == status["logical_tokens"]
                stop = status["status"] != "closed"
                if stop:
                    assert status["finished"] >= cutoff and not (root / "endpoints.json").exists()
                    assert (
                        "model_service_error" in status["error"] or "user_pause" in status["error"]
                    )
                end = {} if stop else read(root / "endpoints.json")
                code = end.get("code", {})
                if end:
                    assert type(code["resolved"]) is bool
                    patch = read(root / "prediction.json")["model_patch"].encode(
                        "utf8", "surrogateescape"
                    )
                    assert sha256(patch).hexdigest() == code["patch"]
                osa = [x for x in calls if x["role"] == "osa"]
                result = dict(
                    seed=seed,
                    task=task,
                    arm=a,
                    classification="user_stop" if stop else "scored",
                    raw=status["status"],
                    termination=status.get("termination"),
                    code=code.get("resolved"),
                    signed=None
                    if stop or a == "S"
                    else status.get("termination") == "terminal_DELIVERED",
                    delivery=end.get("delivery", {}).get("resolved"),
                    patch=code.get("patch"),
                    tokens=tokens,
                    opening_tokens=status["opening_tokens"],
                    physical=tokens - (opening["tokens"] if a == "D" else 0),
                    input=sum(x["input_tokens"] for x in logical),
                    output=sum(x["output_tokens"] for x in logical),
                    reasoning=sum(x["reasoning_tokens"] or 0 for x in logical),
                    requests=len(logical),
                    osa_tokens=sum(x["total_tokens"] for x in osa),
                    osa_seconds=round(sum(x["seconds"] for x in osa), 2),
                    minutes=round(
                        (status["finished"] - read(root / "started.json")["time"]) / 60, 2
                    ),
                    path=str(root.relative_to(WORK)),
                    raw_error=status.get("error"),
                    report=code.get("receipt"),
                    decision_output=sum(x["output_tokens"] for x in osa),
                    decision_thinking=sum(x.get("reasoning_tokens") or 0 for x in osa),
                    reported_failures="|".join(
                        v
                        for p in (
                            WORK
                            / (
                                "scores-native-" + str(seed)
                                if a == "S"
                                else "scores"
                                if seed == 318
                                else "scores-319"
                            )
                            / ("Q-" + a)
                            / task
                        ).rglob("report.json")
                        for c in read(p)[task]["tests_status"].values()
                        for v in c["failure"]
                    )
                    if end
                    else None,
                )
                if end and a != "S":
                    stats, tests = actions(ep, code)
                    result.update(stats)
                    checks.extend(dict(seed=seed, task=task, arm=a, **z) for z in tests)
                    if a == "D":
                        dec.extend(decisions(ep, calls, task))
                        links.extend(track(ep, task, seed, result["code"], result["delivery"]))
                out.append(result)
    keys = list(out[0])
    keys += sorted(set().union(*(x.keys() for x in out)) - set(keys))
    out = [{k: x.get(k) for k in keys} for x in out]
    scored = [x for x in out if x["classification"] == "scored"]
    main = [x for x in scored if x["seed"] == 318]
    common = [x for x in main if sum(y["task"] == x["task"] for y in main) == 4]
    minus = [x for x in common if x["task"] != plan["sensitivity_exclusion"]]
    main_minus = [x for x in main if x["task"] != plan["sensitivity_exclusion"]]
    assert len(out) == 64 and len(scored) == 53 and len(common) == 40
    assert (
        sum(x["physical"] for x in out)
        == read(WORK / "outcomes/summary.json")["physical_receipts_tokens"]
    )
    bands = {
        k: dict(
            n=len(g), logical=sum(x["tokens"] for x in g), physical=sum(x["physical"] for x in g)
        )
        for k, g in [
            ("scored", scored),
            ("interrupted", [x for x in out if x not in scored]),
            ("all", out),
        ]
    }
    summary = dict(
        cutoff=STOP.read_text().strip(),
        finished=datetime.fromtimestamp(events[-1]["time"]).astimezone().isoformat(),
        protocol=digest(PLAN),
        diagnostics=diagnostics(out),
        accounting=bands,
        primary=sum_group(main),
        primary_minus_prefix=sum_group(main_minus),
        matched=sum_group(common),
        without_prefix=sum_group(minus),
        repeat=sum_group([x for x in scored if x["seed"] == 319]),
        paired=paired(common),
        paired_minus_prefix=paired(minus),
        decisions={
            s: dict(
                n=len(g),
                calls=sum(x["calls"] for x in g),
                tokens=sum(x["tokens"] for x in g),
                seconds=round(sum(x["seconds"] for x in g), 2),
            )
            for s in sorted({x["status"] for x in dec})
            if (g := [x for x in dec if x["status"] == s])
        },
        dims=Counter(k for x in dec if x["dimensions"] for k in x["dimensions"].split("|")),
        responses=Counter(k for x in dec for k in x["diagnoses"].split("|") if k),
        cleanup=dict(
            managed=48, native=16, released=[e["unit"] for e in events if e["event"] == "released"]
        ),
    )
    OUT.mkdir(exist_ok=True, parents=True)
    for f, rows in [("runs", out), ("openings", openings), ("decisions", dec), ("tests", checks)]:
        save(f + ".csv", rows)
    for f, data in [("summary", summary), ("assignments", links)]:
        (OUT / (f + ".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    print(bands)


if __name__ == "__main__":
    main()
