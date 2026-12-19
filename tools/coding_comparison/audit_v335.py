"""Read-only outcome and mechanism review. No scores sent back into model trajectories."""

import json
import csv
from pathlib import Path
from collections import Counter
from statistics import mean
import random
import re
import sys
from run_local_v335 import PLAN, WORK, read, folder, ARMS, ROOT

CHECKS = {"run_tests", "run_patch_review_tests"}
EDITS = {
    "write_file",
    "replace_file",
    "create_file",
    "delete_file",
    "rename_file",
    "resolve_conflict",
}


def get(p):
    return read(p) if p.exists() else {}


def compare(values):
    if not values:
        return dict(n=0)
    rng = random.Random(335)
    draws = sorted(sum(rng.choices(values, k=len(values))) / len(values) for _ in range(5000))
    return dict(
        n=len(values),
        mean_delta=mean(values),
        wins=values.count(1),
        losses=values.count(-1),
        ties=values.count(0),
        descriptive_paired_bootstrap_95=[draws[124], draws[4874]],
    )


def contrasts(rows):
    by = {(r["task"], r["arm"]): r for r in rows}
    tasks = sorted({r["task"] for r in rows})
    result = {}
    for h, lower in [("K", "S"), ("I", "K"), ("D", "I"), ("D", "S"), ("D", "K")]:
        for metric in ["code"] if lower == "S" else ["code", "delivery"]:
            vals = []
            for t in tasks:
                a, b = (by[t, k][metric] for k in (h, lower))
                if type(a) is bool and type(b) is bool:
                    vals.append(int(a) - int(b))
            result[h + "-" + lower + "/" + metric] = dict(
                **compare(vals), unpaired=len(tasks) - len(vals)
            )
    return result


def expected(operations):
    """Tool-class indicator only. Semantic assignment fit needs source review."""
    tools = set()
    for op in operations:
        if op["operation"].startswith("REMOVE"):
            continue
        role = op.get("role")
        if role in {"implement", "repair_candidate", "resume_implementation"}:
            tools |= EDITS
        elif role == "release_candidate":
            tools |= {"fix_patch"}
        elif role == "check_publication":
            tools |= {"open_patch_review", "run_patch_review_tests"}
        elif role in {"verify", "independent_test_designer", "regression_auditor"}:
            tools |= CHECKS
        elif role == "integrate":
            tools |= {"integrate_patch"}
        elif role == "handoff":
            tools |= {"send_message", "fix_patch"}
    return tools


def track(ep, task, seed, code, delivery):
    """At most one latest assignment per actor per action. Keep non-code evidence for review."""
    events = read(ep / "boundary.json")["outcomes"]
    decisions = read(ep / "result.json")["decisions"]
    by_step = {x["opportunity"]: x for x in decisions if x["status"] == "CHANGE"}
    pending = {}
    seen = set()
    messages = {}
    publications = {}
    adopted = []
    links = []
    for n, e in enumerate(events, 1):
        m = e["worker_id"]
        r = e.get("response") or {}
        a = e.get("decision") or {}
        t = a.get("action")
        args = a.get("arguments") or {}
        v = r.get("result") or {}
        active = pending.get(m)
        if active:
            active["opportunities"] += 1
            usable = bool(r.get("ok")) and (
                t not in CHECKS or bool((v.get("versioned_test") or {}).get("executed_case_count"))
            )
            kinds = expected(active["operations"])
            if active["opportunities"] == 1:
                active["first_action"] = [n, t, bool(r.get("ok"))]
                active["first_kind_match"] = bool(usable and t in kinds) if kinds else None
            if usable and t in kinds and not active["matched_tool_class"]:
                active["matched_tool_class"] = [n, t]
            if r.get("ok") and active["first_accepted"] is None:
                active["first_accepted"] = [n, t]
        if r.get("ok"):
            product = None
            if t in CHECKS:
                test = v.get("versioned_test") or {}
                material = test.get("evidence_binding", {})
                if material.get("verification") == "selected_cases_only":
                    product = (
                        "checked",
                        test["files_sha256"],
                        json.dumps(test.get("test_command"), sort_keys=True),
                        test["execution_status"],
                        test.get("named_outcomes_digest"),
                    )
            elif t == "fix_patch" and v.get("files_sha256"):
                product = ("published", v["files_sha256"])
            elif t == "send_message" and v.get("message_sequence"):
                body = args.get("body", "")
                disposition = re.search(
                    r"(?im)^Responds-To:\s*(\d+)\s+(accepted|disputed|deferred)\b", body
                )
                if disposition:
                    link = messages.get(int(disposition[1]))
                    if link and link[1] == m and link[2] == args.get("recipient"):
                        link[0]["dispositions"].append([n, disposition[2].lower()])
                if v.get("public_finding") or re.search(
                    r"(?im)^(Finding|Counterexample|Evidence)\s*:", body
                ):
                    product = ("claim_to_review", " ".join(body.casefold().split()))
            elif t == "integrate_patch":
                pid = args.get("patch_id")
                link = publications.get(pid)
                if link and link[1] != m:
                    link[0]["integrations"].append([n, pid, m])
                    if v.get("paths"):
                        link[0]["changed_paths_on_adoption"].append(n)
                    adopted.append((link[0], v.get("source_reference"), m))
            for rec, ref, actor in adopted:
                vt = v.get("versioned_test") or {}
                if (
                    t in CHECKS
                    and actor == m
                    and ref
                    and ref == vt.get("source_reference")
                    and vt.get("executed_case_count")
                ):
                    rec["checks_after_integration"].append([n, vt["execution_status"]])
            if product and product not in seen:
                seen.add(product)
                if active:
                    active["outputs_to_review"].append([n, product[0]])
                    if t == "fix_patch":
                        publications[v["patch_id"]] = (active, m)
                    if t == "send_message":
                        messages[v["message_sequence"]] = (active, args.get("recipient"), m)
        if n in by_step:
            dec = by_step[n]
            for actor in sorted(set(o.get("member") for o in dec["completed"] if o.get("member"))):
                rec = dict(
                    task=task,
                    seed=seed,
                    step=n,
                    member=actor,
                    operations=[o for o in dec["completed"] if o.get("member") == actor],
                    comparison=dec.get("comparison", []),
                    opportunities=0,
                    first_action=None,
                    first_kind_match=None,
                    matched_tool_class=None,
                    first_accepted=None,
                    outputs_to_review=[],
                    dispositions=[],
                    integrations=[],
                    changed_paths_on_adoption=[],
                    checks_after_integration=[],
                    team_code=code,
                    team_delivery=delivery,
                    independence="requires_source_review",
                    causal_effect="unknown",
                )
                pending[actor] = rec
                links.append(rec)
    return links


def summarize(rows):
    result = {}
    for arm in "SKID":
        group = [r for r in rows if r["arm"] == arm]
        concluded = [r for r in group if r["state"] == "closed"]
        seconds = [r["seconds"] for r in concluded if r["seconds"] is not None]
        success = sum(r["delivery"] is True for r in concluded) if arm != "S" else None
        result[arm] = dict(
            expected=len(group),
            closed=len(concluded),
            code=sum(r["code"] is True for r in concluded),
            code_failed=sum(r["code"] is False for r in concluded),
            technical_unknown=sum(r["state"] == "technical_unknown" for r in group),
            completed_team_tokens=sum(r["team_tokens"] for r in concluded),
            fallback=sum(r["opening"] == "fallback" for r in concluded),
            initial_roster_sizes=Counter(
                r["initial_members"] for r in concluded if r["initial_members"] is not None
            ),
            unknown=sum(r["code"] is None for r in concluded),
            signed=None if arm == "S" else sum(r["signed"] is True for r in concluded),
            correct_delivery=success,
            avg_team_tokens=mean(r["team_tokens"] for r in concluded) if concluded else None,
            mean_seconds=mean(seconds) if seconds else None,
            tokens_per_success=sum(r["team_tokens"] for r in concluded) / success
            if success
            else None,
        )
    return dict(groups=result, paired=contrasts(rows))


def main(out):
    plan = read(PLAN)
    rows = []
    links = []
    reflection = []
    for seed, ids in [(318, plan["primary"]), (319, plan["secondary"])]:
        for task in ids:
            starts = []
            for group in ARMS:
                gen = folder(seed)
                if group == "Q-S" and gen.with_name(gen.name + "-native").is_symlink():
                    gen = gen.with_name(gen.name + "-native")
                d = gen / group / task
                ep = d / "episode"
                status = get(d / "generation-status.json")
                end = get(d / "endpoints.json")
                state = status.get(
                    "status", "running" if (d / "started.json").exists() else "waiting"
                )
                if state == "closed" and not end:
                    state = "pending_grade"
                token = status.get("logical_tokens")
                if state == "closed":
                    token = (
                        sum(x["total_tokens"] for x in read(d / "local-calls.json"))
                        + status["opening_tokens"]
                    )
                    assert token == status["logical_tokens"]
                opening = get(d / "opening.json")
                if group in ["Q-I", "Q-D"] and opening:
                    starts.append(opening)
                item = dict(
                    task=task,
                    seed=seed,
                    arm=group[-1],
                    state=state,
                    code=end.get("code", {}).get("resolved"),
                    delivery=end.get("delivery", {}).get("resolved"),
                    signed=None
                    if group == "Q-S" or not end
                    else status["termination"] == "terminal_DELIVERED",
                    team_tokens=token,
                    termination=status.get("termination"),
                    opening=opening.get("status"),
                    opening_tokens=opening.get("tokens", 0),
                    own_model_tokens=(token - opening.get("tokens", 0))
                    if token is not None
                    else None,
                    initial_members=len(opening["graph"]["members"])
                    if opening.get("graph")
                    else (1 if group == "Q-S" else None),
                    seconds=round(status["finished"] - read(d / "started.json")["time"], 1)
                    if "finished" in status
                    else None,
                )
                rows.append(item)
                if group == "Q-D" and end:
                    links.extend(track(ep, task, seed, item["code"], item["delivery"]))
                if end:
                    reflection.append(
                        dict(
                            **item,
                            source=str(d.relative_to(ROOT)),
                            roles=[
                                "organization",
                                "implementation",
                                "diagnosis",
                                "verification",
                                "integration",
                                "system",
                            ]
                            if group != "Q-S"
                            else ["single", "system"],
                            review_status="not_injected",
                            failure_reason=None,
                        )
                    )
            if len(starts) == 2:
                assert starts[0] == starts[1]
    if out == WORK / "native-snapshot" and (WORK / "outcomes").is_dir():
        out = WORK / "outcomes"
    out.mkdir(exist_ok=True, parents=True)
    with (out / "episodes.csv").open("w") as f:
        writer = csv.DictWriter(f, list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    mainrows = [r for r in rows if r["seed"] == 318]
    second = [r for r in rows if r["seed"] == 319]
    ref = {(r["task"], r["arm"]): r for r in mainrows}
    summary = dict(
        primary=summarize(mainrows),
        # Count shared openings once, even if the corresponding dynamic worker has not started.
        physical_receipts_tokens=sum(
            sum(c["total_tokens"] for c in read(f))
            for seed in (318, 319)
            for gen in [folder(seed), folder(seed).with_name(folder(seed).name + "-native")]
            for pattern in ("Q-?/*/local-calls.json", "openings/Q/*/local-calls.json")
            for f in gen.glob(pattern)
        ),
        without_prefix=summarize(
            [r for r in mainrows if r["task"] != plan["sensitivity_exclusion"]]
        ),
        repeat=summarize(second),
        flips=[
            (r["task"], r["arm"])
            for r in second
            if type(r["code"]) is bool
            and type(ref[r["task"], r["arm"]]["code"]) is bool
            and r["code"] != ref[r["task"], r["arm"]]["code"]
        ],
        status=Counter(r["state"] for r in rows),
        interpretation="Only paired scored tasks contribute to observed differences. A change can target several actors. Tool class and reported acceptance are proxies, not independent value.",
        mechanisms=dict(
            changes=len({(x["task"], x["seed"], x["step"]) for x in links}),
            assigned_actors=len(links),
            with_opportunity=sum(bool(x["opportunities"]) for x in links),
            classifiable_first=sum(x["first_kind_match"] is not None for x in links),
            first_tool_match=sum(x["first_kind_match"] is True for x in links),
            output_candidates=sum(len(x["outputs_to_review"]) for x in links),
            integrations=sum(len(x["integrations"]) for x in links),
            changed_paths=sum(len(x["changed_paths_on_adoption"]) for x in links),
            same_version_rechecks=sum(len(x["checks_after_integration"]) for x in links),
        ),
    )
    for f, z in [("summary", summary), ("trace-review", links), ("reflection-index", reflection)]:
        (out / (f + ".json")).write_text(json.dumps(z, indent=2) + "\n")
    print(summary["status"])


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else WORK / "outcomes")
