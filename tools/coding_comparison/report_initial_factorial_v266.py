"""Reconcile all factorial endpoints, shared-plan debits, actual provider costs and work evidence."""

from collections import Counter
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import json
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from run_initial_factorial_v266 import (
    ARMS,
    ART,
    GEN,
    ROOT,
    TEAM,
    CAP,
    read,
    save,
    usage,
    db,
    digest,
)
from report_react_v264 import products
from report_osa_panel25_v265 import collect_calls, concurrency
from proworksim import software_evidence_v262 as world_contract
from proworksim.storage import Store
from proworksim.software_organization_performance_v214 import BundleCache
from proworksim.software_public_test_history import root_pytest_nodes
from proworksim.software_benchmark_candidates_v054 import checked


def closed_world(ep):
    w = object.__new__(world_contract.World)
    w.store = Store(ep / "prepared/world")
    w.bundle_cache = BundleCache()
    w.state = w.store.load()
    leaves = {
        k: w._completion_current(k) for k, row in w.dynamic()["work"].items() if not row["children"]
    }
    view = w.final_validation("member_001")
    return dict(
        leaves=leaves,
        open_packets=[k for k, done in leaves.items() if not done],
        version=view["source_reference"],
        final_stage=view["stage"],
        matching_final_test=view["exact_final_test"],
        final_patch=view["patch_id"],
        verified_requirements=view.get("verified_requirement_claims", []),
    ), w.state["software_events"]


def terminal_effects(ep, events, decisions):
    ordered = read(ep / "boundary.json")["outcomes"]
    # The action at the reorganization opportunity happened before the decision was made.
    first_change = min(
        (d["opportunity"] for d in decisions if d["status"] == "CHANGE"), default=len(ordered)
    )
    initial_tools = Counter()
    opening_patches = set()
    initial_peer_checks = []
    verified_cross_adoptions = []
    fixed = {}
    handoffs = []
    integrations = []
    messages = []
    seen = {}
    possible = []
    rejects = Counter()
    binding_refusals = []
    test_by_member = {}
    test_sequences = {}
    pattern = r"(?<![\w/])(?:[A-Za-z_][\w.-]*/)+[A-Za-z_][\w.-]*\.py(?:[:]{2}[\w.\[\]-]+)*"
    for i, o in enumerate(ordered, 1):
        a = o.get("worker_id")
        d = o.get("decision") or {}
        r = o.get("response") or {}
        v = r.get("result") or {}
        args = d.get("arguments") or {}
        tool = d.get("action")
        seen.setdefault(a, set())
        if not r.get("ok"):
            error = (r.get("error") or {}).get("rejection") or {}
            code = error.get("code")
            if code:
                rejects[code] += 1
            if code in {"unknown_published_patch", "unbound_product", "unbound_product_evidence"}:
                product = args.get("work_product") or {}
                binding_refusals.append(
                    dict(
                        step=i,
                        member=a,
                        tool=tool,
                        code=code,
                        command=r.get("command_id"),
                        patch=args.get("patch_id"),
                        task=args.get("task_id"),
                        order=product.get("order"),
                        requirement=product.get("requirement"),
                        evidence=product.get("evidence_sequences", []),
                    )
                )
            continue
        if i <= first_change and tool:
            initial_tools[a] += 1
        if tool in ("fix_patch", "complete_work") and v.get("patch_id"):
            fixed[v["patch_id"]] = a
            if i <= first_change:
                opening_patches.add(v["patch_id"])
        if tool == "handoff_patch" and v.get("handoff_sequence"):
            handoffs.append(v["handoff_sequence"])
        if tool == "integrate_patch" and v.get("patch_id") and v.get("conflict_count") == 0:
            integrations.append(
                dict(
                    step=i,
                    patch=v["patch_id"],
                    producer=fixed.get(v["patch_id"]),
                    consumer=a,
                    source=v.get("source_reference"),
                    files=v.get("files_sha256"),
                    metadata=v.get("entry_metadata_sha256"),
                )
            )
        if tool in ("run_tests", "run_patch_review_tests") and v.get("versioned_test"):
            test_by_member[a] = test_by_member.get(a, 0) + 1
            test_sequences[r["command_id"]] = v["versioned_test"]["test_sequence"]
            ref = v["versioned_test"]
            pid = ref.get("patch_id") or args.get("patch_id")
            if (
                i <= first_change
                and tool == "run_patch_review_tests"
                and pid
                and fixed.get(pid) not in (None, a)
                and ref.get("execution_status") in ("PASSED", "FAILED")
            ):
                initial_peer_checks.append(
                    dict(
                        patch=pid,
                        member=a,
                        receipt=ref["test_sequence"],
                        status=ref["execution_status"],
                    )
                )
            for integ in integrations:
                if (
                    integ["step"] < i
                    and integ["consumer"] == a
                    and integ["producer"] not in (None, a)
                    and integ["source"]
                    and integ["files"]
                    and integ["metadata"]
                    and ref.get("source_reference") == integ["source"]
                    and ref.get("files_sha256") == integ["files"]
                    and ref.get("entry_metadata_sha256") == integ["metadata"]
                    and ref.get("execution_status") == "PASSED"
                ):
                    verified_cross_adoptions.append(
                        dict(
                            patch=integ["patch"],
                            integration_opportunity=integ["step"],
                            test=ref["test_sequence"],
                        )
                    )
        if (
            tool == "send_message"
            and v.get("message_sequence")
            and v.get("recipient") in ("member_001", "member_002")
            and v["recipient"] != a
        ):
            body = args.get("body", "")
            refs = set(re.findall(pattern, body))
            to = v["recipient"]
            messages.append(
                dict(
                    sequence=v["message_sequence"],
                    step=i,
                    actor=a,
                    to=to,
                    new_path_refs=sorted(refs - seen.get(to, set())),
                    body_sha256=sha256(body.encode()).hexdigest(),
                )
            )
            continue
        if tool in (
            "read_file",
            "write_file",
            "replace_file",
            "run_tests",
            "run_patch_review_tests",
            "search_repository",
            "search_file",
        ):
            refs = set(re.findall(pattern, json.dumps(args)))
            for m in messages:
                matched = sorted(refs & set(m["new_path_refs"]) - seen[a])
                if m["to"] == a and matched:
                    possible.append(
                        dict(
                            message_sequence=m["sequence"],
                            later_action=r.get("command_id"),
                            paths=matched,
                            tool=tool,
                        )
                    )
            seen[a].update(refs)
    checks = []
    repeated = Counter(d["event"]["id"] for d in decisions)
    for d in decisions:
        ev = d["event"]
        target = ev.get("target")
        prior = ev.get("source") or {}
        later = []
        if (
            ev["type"] in ("failure", "regression")
            and isinstance(target, str)
            and prior.get("object_id")
        ):
            source_seq = test_sequences.get(ev.get("command"))
            for e in events:
                ref = e.get("source_reference") or {}
                seq = e.get("sequence")
                if (
                    e.get("kind") == "test"
                    and seq
                    and e.get("actor_id") == ev.get("member")
                    and ref.get("object_id") == prior["object_id"]
                    and ref != prior
                    and root_pytest_nodes(e).get(target) == "passed"
                ):
                    # Event order in the public world is authoritative. Older passes are not resolutions.
                    if source_seq is not None and seq > source_seq:
                        later.append(seq)
            checks.append(
                dict(
                    decision=d["id"],
                    target=target,
                    source_sequence=source_seq,
                    later_public_passes=later,
                )
            )
    return dict(
        opening_window=dict(
            through_opportunity=first_change,
            accepted_actions_by_member=initial_tools,
            fixed_patches=sorted(opening_patches),
            exact_independent_patch_tests=initial_peer_checks,
            peer_integrations=[
                x["patch"]
                for x in integrations
                if x["step"] <= first_change and x["producer"] not in (None, x["consumer"])
            ],
        ),
        cross_adoptions_with_later_exact_passing_test=verified_cross_adoptions,
        initial_actor=ordered[0].get("worker_id") if ordered else None,
        initial_tool=(ordered[0].get("decision") or {}).get("action") if ordered else None,
        patch_authors=fixed,
        addressed_handoffs=len(handoffs),
        cross_member_integrations=[
            e for e in integrations if e["producer"] and e["producer"] != e["consumer"]
        ],
        version_bound_tests=test_by_member,
        peer_messages=len(messages),
        possible_informal_use=possible,
        rejections=rejects,
        binding_refusals=binding_refusals,
        repeat_identical_event_ids=sum(v - 1 for v in repeated.values()),
        named_test_followups=checks,
    )


def official(iid, endpoint):
    for attempt in reversed(endpoint.get("attempts", [])):
        if type(attempt.get("resolved")) is not bool:
            continue
        path = ROOT / attempt["path"]
        matches = list(path.parent.glob("logs/run_evaluation/*/*/*/report.json"))
        if len(matches) == 1:
            report = read(matches[0])[iid]
            return dict(
                path=str(matches[0].relative_to(ROOT)),
                sha256=sha256(matches[0].read_bytes()).hexdigest(),
                tests={
                    k: dict(passed=len(v.get("success", [])), failed=v.get("failure", []))
                    for k, v in report.get("tests_status", {}).items()
                },
            )
    return None


def planning_quality(scored):
    rows = []
    for row in read(ART / "intake.json")["rows"]:
        iid = row["instance_id"]
        bound = read(ART / "bound-plans" / (iid + ".json"))
        review = read(ART / "reviews" / (iid + ".json"))
        supplemental = ART / "supplemental-review" / (iid + ".json")
        if supplemental.is_file():
            review = read(supplemental)
        draft = None
        for path in (GEN / "planning" / iid / "builder/api").glob("*/request.json"):
            if read(path)["payload"]["request_id"].endswith(":draft"):
                body = read(path.with_name("response.json"))
                calls = body["choices"][0]["message"].get("tool_calls") or []
                if len(calls) == 1:
                    try:
                        draft = json.loads(calls[0]["function"]["arguments"])
                    except ValueError:
                        pass
        plan = bound["original_proposal"]
        verdict = review.get("review", {})
        label = review.get("planned_label")
        preference = verdict.get("preference")
        other = "B" if label == "A" else "A"
        graph = bound.get("planned", {}).get("graph", {})
        rows.append(
            dict(
                task=iid,
                repo=row["repo"],
                stratum=row["stratum"],
                scored=iid in scored,
                compiled=bound["status"] == "compiled",
                reason=bound.get("reason"),
                draft_packages=len(draft["packages"])
                if draft and isinstance(draft.get("packages"), list)
                else None,
                final_packages=len(plan["packages"]),
                overlapping_first_draft=bool(
                    draft
                    and len([v for pkg in draft.get("packages", []) for v in pkg["scope"]])
                    != len({v for pkg in draft.get("packages", []) for v in pkg["scope"]})
                ),
                native_owners=[p["owner"] for p in graph.get("packages", [])],
                requested_staff=plan["staffing_interest"],
                reviewer_preference="OSA"
                if preference == label and label
                else "default"
                if preference == other
                else preference,
                blind_planned=verdict.get(label),
                blind_default=verdict.get(other),
                supplemental_review=supplemental.exists(),
                initial_priority=graph.get("schedule", []),
            )
        )
    return rows


def summarize():
    closed = read(ART / "queue-closed.json")
    protocol = read(ART / "factorial-protocol.json")
    rows = []
    spans = []
    windows = []
    for task in protocol["rows"]:
        iid = task["instance_id"]
        openings = {}
        for arm in ARMS:
            base = GEN / arm / iid
            g = (
                read(base / "generation-status.json")
                if (base / "generation-status.json").exists()
                else {}
            )
            ep = ROOT / g["episode"] if g.get("episode") else base / "episode"
            end = read(base / "endpoints.json") if (base / "endpoints.json").exists() else {}
            openfile = ep / "opening.json"
            o = read(openfile) if openfile.exists() else {}
            bill = usage(iid, arm)
            paid = bill.get("settled", dict(tokens=0, nanoyuan=0, calls=0))
            credit = task["planning_tokens"] if arm in ("I", "ID") else 0
            money = usage(iid, "PLAN")["settled"]["nanoyuan"] if credit else 0
            r = dict(
                task=iid,
                repo=task["repo"],
                arm=arm,
                generation=g.get("status", "technical_unknown"),
                termination=g.get("termination"),
                error=g.get("error"),
                endpoints={k: e.get("resolved") for k, e in end.items()},
                submitted=end.get("delivery", {}).get("tree") is not None,
                grade_status={k: e["status"] for k, e in end.items()},
                candidate_hashes={
                    k: {"tree": e.get("tree"), "patch": e.get("patch")} for k, e in end.items()
                },
                physical=paid,
                planning_debit=credit,
                logical_tokens=paid["tokens"] + credit,
                attributed_nanoyuan=paid["nanoyuan"] + money,
                opening_hash=o.get("bound_hash"),
                episode=str(ep.relative_to(ROOT)),
                records={
                    key: dict(
                        path=str(f.relative_to(ROOT)), sha256=sha256(f.read_bytes()).hexdigest()
                    )
                    for key, f in [
                        ("generation", ep / "result.json"),
                        ("boundary", ep / "boundary.json"),
                        ("opening", openfile),
                        ("candidates", ep / "candidate-lock.json"),
                        ("endpoints", base / "endpoints.json"),
                    ]
                    if f.exists()
                },
                scorer=official(iid, end.get("code", {})),
            )
            if o:
                assert (
                    o["worker_opportunities"] == 0
                    and o["project_hash"] == task["project_hash"]
                    and o["worker_allocation"] == TEAM - credit
                )
                openings[arm] = (o["bound_hash"], o["worker_message_hash"], digest(o["after"]))
            if g.get("status") == "closed":
                assert r["logical_tokens"] == g["logical_tokens"] and r["logical_tokens"] <= TEAM
                locked = read(checked(read(ep / "candidate-lock.json")))
                for endpoint, key in [
                    ("code", "terminal_code"),
                    ("delivery", "last_legal_delivery"),
                ]:
                    if endpoint in end:
                        tree = read(checked(locked[key]))["tree_sha256"] if locked[key] else None
                        if tree != end[endpoint]["tree"]:
                            raise ValueError(
                                f"Candidate identity differs for {iid}/{arm}/{endpoint}"
                            )
                raw = read(ep / "result.json")
                r["wall_seconds"] = raw["finished"] - raw["started"]
                windows.append((raw["started"], raw["finished"]))
                r["world"], events = closed_world(ep)
                calls, intervals = collect_calls(ep)
                spans.extend(intervals)
                r["use"] = calls
                assert (
                    paid["tokens"] == calls["usage"]["total_tokens"]
                    and paid["nanoyuan"] == calls["usage"]["peak_cost_nanoyuan"]
                    and paid["calls"] == calls["usage"]["calls"]
                )
                decisions, mem, stats = products(ep, iid, arm, end, {"new_tokens": paid["tokens"]})
                changes = [d for d in decisions if d["status"] == "CHANGE"]
                assigned = {m["decision_key"]: m["actor"] for m in mem}
                r["decisions"] = Counter(d["status"] for d in decisions)
                r["triggers"] = Counter(d["event"]["type"] for d in decisions)
                r["work"] = terminal_effects(ep, events, decisions)
                r["work"]["public_test_commands"] = stats["public_command_count"]
                r["work"]["public_test_command_seconds"] = stats["public_command_seconds"]
                turns = o["after"]["priority"]
                r["opening_priority_matched"] = (
                    r["work"]["initial_actor"] == turns[0] if turns else None
                )
                del events
                r["change_evidence"] = [
                    dict(
                        key=d["id"],
                        trigger=d["event"]["type"],
                        kind=(d["expected"] or {}).get("kind"),
                        producer=assigned.get(d["id"]),
                        planned_product=d["expected"],
                        first=d["first_actual_action"],
                        matched=d["first_matched"],
                        evidence=d["evidence"],
                    )
                    for d in changes
                ]
                r["yield_counts"] = dict(
                    activated=len(changes),
                    actor_acted=sum(bool(d["first_actual_action"]) for d in changes),
                    matched_and_ok=sum(
                        bool(d["first_matched"] and d["first_actual_action"]["ok"]) for d in changes
                    ),
                    formed=stats["product_formed"],
                    adopted=stats["documented_adoptions"],
                    validated=stats["contract_validated"],
                    useful=sum(
                        bool(
                            d["evidence"].get("formed")
                            and not d["evidence"].get("duplicate_source")
                            and d["evidence"].get("adopted")
                            and d["evidence"].get("validated")
                        )
                        for d in changes
                    ),
                )
                r["cleaned"] = read(ep / "actor/cleanup.json")["owned_actor_removed"]
            rows.append(r)
        for a, b in [("K", "D"), ("I", "ID")]:
            if a in openings and b in openings and openings[a] != openings[b]:
                raise ValueError("The two arms received different opening states")
    group = {}
    for arm in ARMS:
        group_rows = [r for r in rows if r["arm"] == arm]
        evidence = Counter()
        decisions = Counter()
        triggers = Counter()
        for r in group_rows:
            evidence.update(r.get("yield_counts", {}))
            decisions.update(r.get("decisions", {}))
            triggers.update(r.get("triggers", {}))
        group[arm] = dict(
            n=len(group_rows),
            code=sum(r["endpoints"].get("code") is True for r in group_rows),
            delivery=sum(r["endpoints"].get("delivery") is True for r in group_rows),
            unknown_code=sum(r["endpoints"].get("code") is None for r in group_rows),
            unknown_delivery=sum(r["endpoints"].get("delivery") is None for r in group_rows),
            submitted=sum(r["submitted"] for r in group_rows),
            logical_tokens=sum(r["logical_tokens"] for r in group_rows),
            generation_tokens=sum(r["physical"]["tokens"] for r in group_rows),
            nanoyuan=sum(r["attributed_nanoyuan"] for r in group_rows),
            decisions=decisions,
            triggers=triggers,
            yield_counts=evidence,
        )
    paired = {}
    for iid in (r["instance_id"] for r in protocol["rows"]):
        arms = {r["arm"]: r["endpoints"].get("delivery") for r in rows if r["task"] == iid}
        contrasts = {
            n: None if a is None or b is None else int(a) - int(b)
            for n, a, b in [
                ("I-K", arms["I"], arms["K"]),
                ("D-K", arms["D"], arms["K"]),
                ("ID-I", arms["ID"], arms["I"]),
                ("ID-D", arms["ID"], arms["D"]),
            ]
        }
        contrasts["interaction"] = (
            contrasts["ID-I"] - contrasts["D-K"] if None not in arms.values() else None
        )
        paired[iid] = contrasts
    contrasts_summary = {}
    repo_for = {r["instance_id"]: r["repo"] for r in protocol["rows"]}
    for name in ("I-K", "D-K", "ID-I", "ID-D", "interaction"):
        values = {t: delta[name] for t, delta in paired.items()}
        observed = [delta for delta in values.values() if delta is not None]
        leave_out = {}
        if len(observed) == len(paired):
            for repo in sorted(set(repo_for.values())):
                rest = [delta for t, delta in values.items() if repo_for[t] != repo]
                if rest:
                    leave_out[repo] = 100 * sum(rest) / len(rest)
        contrasts_summary[name] = dict(
            planned=len(values),
            known=len(observed),
            positive=sum(v > 0 for v in observed),
            negative=sum(v < 0 for v in observed),
            tied=observed.count(0),
            paired_pp=100 * sum(observed) / len(observed)
            if observed and len(observed) == len(values)
            else None,
            omit_one_repository_pp=leave_out,
        )
    with db() as c:
        account = [
            dict(arm=a, status=s, calls=n, tokens=t, nanoyuan=m)
            for a, s, n, t, m in c.execute(
                "SELECT arm,status,count(*),sum(tokens),sum(amount) FROM calls "
                "WHERE arm IN ('K','I','D','ID','PLAN','REVIEW') GROUP BY arm,status"
            )
        ]
    spent = sum(r["nanoyuan"] for r in account if r["status"] == "settled")
    held = sum(r["nanoyuan"] for r in account if r["status"] == "pending")
    assert spent + held <= CAP
    repositories = {}
    for r in rows:
        cell = repositories.setdefault(r["repo"], {}).setdefault(
            r["arm"], dict(tasks=0, code=0, delivery=0)
        )
        cell["tasks"] += 1
        for endpoint in ("code", "delivery"):
            cell[endpoint] += int(r["endpoints"].get(endpoint) is True)
    return dict(
        planning=planning_quality({r["instance_id"] for r in protocol["rows"]}),
        arms=group,
        paired=paired,
        paired_summary=contrasts_summary,
        by_repository=repositories,
        account=account,
        cost=dict(
            spent_cny=str(Decimal(spent) / 10**9),
            unsettled_cny=str(Decimal(held) / 10**9),
            remaining_cny=str(Decimal(CAP - spent - held) / 10**9),
        ),
        concurrency=dict(
            peak_generation=concurrency(windows),
            peak_api=concurrency(spans),
            wall_minutes=(closed["time"] - min(a for a, b in windows)) / 60 if windows else None,
        ),
        rows=rows,
    )


if __name__ == "__main__":
    result = summarize()
    save(ART / "results.json", result)
    print(result["arms"], result["cost"], flush=True)
