"""Reconcile vendor bills, final trees and the actual post-decision products of each organization."""

from pathlib import Path
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
import json, sys, mmap

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import run_react_v264 as main
import observe_missing_v264 as supplement
from proworksim.software_context_builder_v230 import compact
from proworksim.software_organization_patch_v247 import sha

ROOT, read, save = main.ROOT, main.read, main.save
SEND = {"send_message", "handoff_patch"}
CHECK = {
    "record_public_check",
    "run_tests",
    "run_patch_review_tests",
    "org_review_patch",
    "read_test_result",
    "review_evidence",
    "complete_evidence",
}
EDITS = {"write_file", "create_file", "delete_file", "replace_file", "rename_file"}


def cny(amount):
    return str(Decimal(amount) / 10**9)


def state_piece(ep):
    path = ep / "prepared/world/control/state.json"
    if not path.exists():
        return {}
    with path.open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
        tag = b'"contract_v262":'
        pos = mm.find(tag)
        if pos < 0:
            return {}
        start = pos + len(tag)
        cap = 65536
        while start < len(mm):
            try:
                obj = json.JSONDecoder().raw_decode(mm[start : start + cap].decode().lstrip())[0]
                if "patch_journal" not in obj:
                    raise ValueError("Not the contract store")
                return obj
            except (json.JSONDecodeError, UnicodeDecodeError):
                if start + cap >= len(mm):
                    raise
                cap *= 2


def tally(ep, tokenize):
    costs = Counter(new_tokens=0, physical_calls=0)
    buckets = Counter()
    manifests = {
        m["request_id"]: m
        for f in (ep / "telemetry").glob("*/*/manifest.json")
        if "request_id" in (m := read(f))
    }
    for folder in ("api", "osa-api"):
        for p in (ep / folder).glob("*/response.json"):
            data = read(p)
            u = data["usage"]
            req = read(p.with_name("request.json"))["payload"]
            n = u["total_tokens"]
            costs["physical_calls"] += 1
            costs["new_tokens"] += n
            costs["input"] += u["prompt_tokens"]
            costs["output"] += u["completion_tokens"]
            costs["cache_hit_input"] += u.get("prompt_cache_hit_tokens", 0)
            if folder == "osa-api":
                costs["osa"] += n
                costs["osa_calls"] += 1
                continue
            meta = manifests.get(req["request_id"])
            if meta is None:
                buckets["worker_unclassified"] += n
                continue
            fields = meta.get("source_estimates", {})
            denom = max(1, sum(fields.values()), meta.get("local_input") or 0, u["prompt_tokens"])
            comm = (u["prompt_tokens"] * fields.get("peer_messages", 0)) // denom
            tests = (u["prompt_tokens"] * fields.get("tests", 0)) // denom
            out_comm = out_tests = 0
            for tc in data["choices"][0]["message"].get("tool_calls") or []:
                fn = tc["function"]
                if fn["name"] in SEND:
                    try:
                        v = json.loads(fn["arguments"])
                    except ValueError:
                        continue
                    for k in (
                        "body",
                        "message",
                        "organization_request",
                        "work_product",
                        "adoption",
                    ):
                        if k in v:
                            out_comm += tokenize(v[k] if isinstance(v[k], str) else compact(v[k]))
                elif fn["name"] in CHECK:
                    out_tests += tokenize(fn.get("arguments", ""))
            scale = max(u["completion_tokens"], out_comm + out_tests, 1)
            comm += out_comm * u["completion_tokens"] // scale
            tests += out_tests * u["completion_tokens"] // scale
            buckets["coordination_content_estimate"] += comm
            buckets["validation_content_estimate"] += tests
            buckets["worker_remaining"] += n - comm - tests
            if req.get("usage_id") == "condenser":
                costs["condenser_subset"] += n
    assert sum(buckets.values()) + costs["osa"] == costs["new_tokens"]
    return {**costs, **buckets}


def products(ep, instance, arm, outcome, allocation):
    c = state_piece(ep)
    j = c.get("patch_journal", {})
    dec = []
    memory = []
    boundary = ep / "boundary.json"
    b = read(boundary) if boundary.exists() else {}
    outcomes = b.get("outcomes", [])
    offset = b.get("opportunities", 0) - len(outcomes)
    decision_files = sorted((ep / "decisions").glob("*/decision.json"))
    changes_at = [
        record["opportunity"]
        for record in map(read, decision_files)
        if record["status"] == "CHANGE"
    ]
    for p in decision_files:
        state = read(p.with_name("state.json"))
        r = read(p)
        q = p.with_name("proposal.json")
        choice = read(q) if q.exists() else {}
        hist = j.get(state["decision_key"], {})
        product = hist.get("fulfillment", {})
        phase = p.with_name("phase-usage.json")
        phases = read(phase) if phase.exists() else []
        entry = dict(
            opportunity=r["opportunity"],
            status=r["status"],
            event=state["project_graph"].get("trigger"),
            operations=r.get("completed", []),
            id=state["decision_key"],
            chosen=choice.get("choice"),
            public_menu_dimensions=sorted(
                {
                    o["dimension"]
                    for cand in state["candidates"].values()
                    for o in cand["operations"]
                }
            ),
            phase_usage=[
                dict(phase=k["phase"], tokens=k["usage"]["total_tokens"], wire=k["wire_sha256"])
                for k in phases
            ],
            expected=choice.get("product"),
            error=r.get("error"),
            evidence=product,
        )
        tr = p.with_name("assessment.json")
        entry["controller_abstention"] = tr.exists() and any(
            a["phase"] == "controller_abstention" for a in read(tr)
        )
        dec.append(entry)
        if r["status"] != "CHANGE":
            continue
        prod = hist.get("expected", {}).get("producer")
        until = next(
            (step for step in changes_at if step > r["opportunity"]), b.get("opportunities", 0)
        )
        follow = [
            (i, e)
            for i, e in enumerate(outcomes, offset + 1)
            if r["opportunity"] < i <= until and e.get("worker_id") == prod
        ]
        first = next(((i, e) for i, e in follow if (e.get("decision") or {}).get("action")), None)
        entry["first_actual_action"] = (
            {
                "opportunity": first[0],
                "tool": first[1]["decision"]["action"],
                "ok": bool((first[1].get("response") or {}).get("ok")),
            }
            if first
            else None
        )
        entry["first_matched"] = bool(
            first
            and (choice.get("product") or {}).get("first_tool") == first[1]["decision"]["action"]
        )
        entry["assigned_member_actions_after_decision"] = sum(
            bool((e.get("decision") or {}).get("action")) for _, e in follow
        )
        consumer = hist.get("expected", {}).get("consumer")
        accepted = [e for _, e in follow if (e.get("response") or {}).get("ok")]
        activity = Counter(e["decision"]["action"] for e in accepted)
        peer_posts = [
            e["response"]["command_id"]
            for e in accepted
            if e["decision"]["action"] == "send_message"
            and (e["decision"].get("arguments") or {}).get("recipient") == consumer
        ]
        entry["observed_worker_activity"] = dict(
            window_end=until,
            accepted_tools=activity,
            sends_to_intended_recipient=peer_posts,
            denied_actions=sum(
                bool(e.get("response")) and not e["response"].get("ok") for _, e in follow
            ),
        )
        memory.append(
            dict(
                task=instance,
                arm=arm,
                decision_key=state["decision_key"],
                public_event=entry["event"],
                prior_graph_sha256=sha(hist.get("source", {})),
                patch=hist.get("patch"),
                resulting_graph_sha256=sha(hist.get("observed", {})),
                planned_product=choice.get("product"),
                actor=prod,
                actual_first_action=entry["first_actual_action"],
                observed_worker_activity=entry["observed_worker_activity"],
                product_receipt=product,
                code=outcome.get("code", {}).get("resolved"),
                delivery=outcome.get("delivery", {}).get("resolved"),
                episode_tokens=allocation["new_tokens"],
            )
        )
    known = [e for e in dec if e["status"] == "CHANGE" and e["expected"]]
    published = [
        e
        for e in known
        if e["evidence"].get("formed") and not e["evidence"].get("duplicate_source")
    ]
    valid = [e for e in published if e["evidence"].get("validated") is True]
    acts = Counter()
    version = {}
    for i, e in enumerate(outcomes, offset + 1):
        d = e.get("decision") or {}
        r = e.get("response") or {}
        v = r.get("result") or {}
        if not r.get("ok"):
            continue
        if v.get("handoff_sequence"):
            acts["delivered_patch"] += 1
        if d.get("action") == "integrate_patch" and v.get("conflict_count") == 0:
            acts["clean_integrations"] += 1
        if v.get("strategy_request"):
            acts["worker_strategy_requests"] += 1
        if v.get("versioned_test") and d.get("action") in ("run_tests", "run_patch_review_tests"):
            acts["public_tests"] += 1
            if v.get("matches_delivery_candidate"):
                acts["tests_of_then_current_final_target"] += 1
        if v.get("delivery_id"):
            acts["formal_submissions"] += 1
            version = v.get("final_validation", {})
    grade = ep.parent / "score-code/receipt.json"
    if version and grade.exists():
        delivery = ep.parent / "score-delivery/receipt.json"
        if delivery.exists() and read(delivery).get("candidate_tree_sha256"):
            assert version["tree_hash"] == read(delivery)["candidate_tree_sha256"], (
                "Submitted and graded tree differ"
            )
    ex = [
        read(f).get("execution", {}) for f in (ep / "public-test-rpc").glob("test-*/response.json")
    ]
    stats = dict(
        activated_with_expected=len(known),
        product_formed=len(published),
        contract_validated=len(valid),
        documented_adoptions=sum(bool(v["evidence"].get("adopted")) for v in published),
        mechanical_integration_verified=sum(
            bool(v["evidence"].get("mechanical_integration_verified")) for v in published
        ),
        produced_by_kind=dict(Counter(r["expected"]["kind"] for r in published)),
        actual_actions=acts,
        final_binding=version,
        public_command_seconds=sum(r.get("wall_seconds") or 0 for r in ex),
        public_command_count=len(ex),
    )
    return dec, memory, stats


@dataclass
class ReportPanel:
    groups: list
    versions: list
    opening: Decimal
    observation_only: list
    unstarted: list
    output: Path


def historical_panel():
    watch = []
    primary = read(main.ART / "outcomes.json")
    groups = [(main.OUT, main.V, primary["rows"])]
    if (supplement.ART / "outcomes.json").exists():
        extras = read(supplement.ART / "outcomes.json")
        groups.append(
            (supplement.OUT, supplement.V, {k: v["arms"] for k, v in extras.items() if "arms" in v})
        )
        watch = [dict(task=k, **v) for k, v in extras.items() if "arms" not in v]
    versions=[main.V,supplement.V,"osa-decision-v263","osa-decision-v263-r1",
              "osa-decision-v263-r2","osa-decision-v263-adjudication"]
    opening=Decimal(read(ROOT / "artifacts/osa-v260-v261-audit/evidence.json")["closing_balance_cny"])
    return ReportPanel(groups,versions,opening,watch,primary["unstarted"],main.ART)


def report(panel=None):
    panel=panel or historical_panel()
    mf = ROOT / "runs/software-benchmark-v055/tokenizer-r1/manifest.json"
    M = main.prior.harness.base.repair.first.M
    tokenize, _ = M.load_official_content_counter(
        mf, manifest_sha256=main.sha256(mf.read_bytes()).hexdigest()
    )
    rows = []
    experience = []
    with main.cash.db() as db:
        for root, version, out in panel.groups:
            for t, arms in out.items():
                for a, v in arms.items():
                    ep = root / t / a / "episode"
                    cost = tally(ep, tokenize)
                    q = db.execute(
                        "select coalesce(sum(tokens),0),coalesce(sum(amount),0),count(*) from calls where method=? and task=? and status='settled'",
                        (version + "/" + a, t),
                    ).fetchone()
                    assert q[0] == cost["new_tokens"] and q[2] == cost["physical_calls"], (
                        t,
                        a,
                        q,
                        cost,
                    )
                    dec, mem, ful = products(ep, t, a, v, cost)
                    experience.extend(mem)
                    generation = ep.parent / v.get("generation_receipt", "episode/result.json")
                    raw = read(generation) if generation.exists() else {}
                    if v["status"] == "closed":
                        assert raw["logical_tokens"] == raw["prefix_tokens"] + cost["new_tokens"]
                    rows.append(
                        dict(
                            task=t,
                            arm=a,
                            episode=version,
                            status=v["status"],
                            termination=v.get("termination"),
                            code=(v.get("code") or {}).get("resolved"),
                            delivery=(v.get("delivery") or {}).get("resolved"),
                            prefix_tokens=raw.get("prefix_tokens"),
                            logical_tokens=v.get("logical_tokens"),
                            wall_seconds=(raw.get("finished") or 0) - (raw.get("started") or 0),
                            cost_cny=cny(q[1]),
                            cost=cost,
                            decisions=dec,
                            fulfillment=ful,
                        )
                    )
        placeholders=",".join("?" for _ in panel.versions)
        totals = db.execute(
            "select method,status,count(*),sum(tokens),sum(amount) from calls "
            f"where substr(method,1,instr(method,'/')-1) in ({placeholders}) group by method,status",
            panel.versions,
        ).fetchall()
        balance = main.CAP - db.execute("select coalesce(sum(amount),0) from calls").fetchone()[0]
    opening = panel.opening
    charged = [r for r in totals if r[1] == "settled"]
    paid = Decimal(sum(r[4] for r in charged)) / 10**9
    actor_receipts = [
        read(path)
        for root, _, _ in panel.groups
        for path in root.glob("*/*/episode/actor/cleanup.json")
    ]
    grade_receipts = [
        read(path)
        for root, _, _ in panel.groups
        for area in ("score-*","retry-*","project-disk-score-*")
        for path in root.glob(f"*/*/{area}/receipt.json")
    ]
    summary = {}
    for arm in main.ARMS:
        group = [r for r in rows if r["arm"] == arm]
        spend = sum(Decimal(r["cost_cny"]) for r in group)
        successes = sum(r["delivery"] is True for r in group)
        decisions = [d for r in group for d in r["decisions"]]
        changes = [d for d in decisions if d["status"] == "CHANGE"]
        summary[arm] = dict(
            planned_on_admitted_tasks=len(group),
            code=sum(r["code"] is True for r in group),
            delivery=sum(r["delivery"] is True for r in group),
            unknown_code=sum(r["code"] is None for r in group),
            unknown_delivery=sum(r["delivery"] is None for r in group),
            cny=str(spend),
            cny_per_correct_delivery=str(spend / successes) if successes else None,
            tokens=sum(r["cost"]["new_tokens"] for r in group),
            logical_tokens=sum(r["logical_tokens"] or 0 for r in group),
            wall_seconds=sum(r["wall_seconds"] for r in group),
            actual_total_organization_tokens=sum(r["cost"].get("osa", 0) for r in group),
            decision_outcomes=dict(Counter(d["status"] for d in decisions)),
            controller_abstentions=sum(d["controller_abstention"] for d in decisions),
            activated_operations=dict(
                Counter(op["operation"] for d in changes for op in d["operations"])
            ),
            actual_first_action=sum(bool(d["first_actual_action"]) for d in changes),
            matched_first_action=sum(d["first_matched"] for d in changes),
            formed=sum(r["fulfillment"]["product_formed"] for r in group),
            adopted=sum(r["fulfillment"]["documented_adoptions"] for r in group),
            activated=sum(r["fulfillment"]["activated_with_expected"] for r in group),
            validated=sum(r["fulfillment"]["contract_validated"] for r in group),
            exact_submissions=sum(
                r["fulfillment"]["actual_actions"].get("formal_submissions", 0) for r in group
            ),
        )
    pairs = {}
    for x, y in (("O1", "K"), ("O2", "O1")):
        values = []
        for task in sorted({r["task"] for r in rows}):
            ar = {r["arm"]: r for r in rows if r["task"] == task}
            if (
                x in ar
                and y in ar
                and ar[x]["delivery"] is not None
                and ar[y]["delivery"] is not None
            ):
                values.append(
                    dict(task=task, delta=int(ar[x]["delivery"]) - int(ar[y]["delivery"]))
                )
        pairs[x + "-" + y] = values
    first_decisions = []
    for t in sorted({r["task"] for r in rows}):
        pair = {r["arm"]: r["decisions"] for r in rows if r["task"] == t}
        if not pair.get("O1") or not pair.get("O2"):
            continue
        one, cont = pair["O1"][0], pair["O2"][0]
        drafts = [
            next((u["wire"] for u in d["phase_usage"] if u["phase"] == "draft"), None)
            for d in (one, cont)
        ]
        first_decisions.append(
            dict(
                task=t,
                same_event=one["event"] == cont["event"],
                identical_input=bool(drafts[0]) and drafts[0] == drafts[1],
                O1=one["status"],
                O2=cont["status"],
            )
        )
    save(
        panel.output / "results.json",
        dict(
            arms=summary,
            task_pairs=pairs,
            paired_first_decisions=first_decisions,
            rows=rows,
            primary_not_admitted=panel.unstarted,
            observation_only=panel.observation_only,
            settlement=totals,
            budget=dict(opening_cny=str(opening), paid_cny=str(paid),
                        paid_calls=sum(r[2] for r in charged), new_tokens=sum(r[3] for r in charged),
                        holds_and_unsettled=sum(r[2] for r in totals if r[1] in {"pending", "block_hold"}),
                        shared_ledger_available_at_read_cny=cny(balance)),
            available_cny=str(opening - paid),
            cleanup=dict(actor_receipts=len(actor_receipts),
                         owned_actors_removed=sum(x.get("owned_actor_removed") is True for x in actor_receipts),
                         other_objects_touched=sum(x.get("other_objects_touched") is True for x in actor_receipts),
                         actor_transport_errors=sum(len(x.get("transport_errors", [])) for x in actor_receipts),
                         official_grade_statuses=dict(Counter(x["status"] for x in grade_receipts)),
                         grade_cleanup_errors=sum(len(x.get("cleanup_errors", [])) for x in grade_receipts)),
        ),
    )
    save(panel.output / "organization-experience.json", experience)
    print(summary, pairs, cny(balance))


if __name__ == "__main__":
    report()
