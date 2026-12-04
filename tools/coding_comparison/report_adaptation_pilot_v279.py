"""Reconcile the frozen four-arm adaptation pilot with its physical ledger and native receipts."""

from collections import Counter, defaultdict
import json
from pathlib import Path
import sqlite3
import sys

from jsonschema import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_adaptation_pilot_v279 as pilot
from audit_pilot_opportunities_v279 import emitted, lines
from report_osa_panel25_v265 import collect_calls, test_details


def billing():
    """Aggregate by original slot, keeping paid reviews separate from solving."""
    ledger = pilot.ROOT / pilot.protocol()["ledger"]
    slots = defaultdict(Counter)
    with sqlite3.connect(f"file:{ledger}?mode=ro", uri=True) as db:
        for arm, task, status, tokens, amount, raw in db.execute(
            "SELECT arm,task,status,tokens,amount,usage FROM calls WHERE arm GLOB ?",
            (pilot.VERSION + "-*",),
        ):
            slot = slots[(task, arm.removeprefix(pilot.VERSION + "-"))]
            if status != "settled":
                slot[status + "_calls"] += 1
                continue
            u = json.loads(raw)
            if tokens != u["prompt_tokens"] + u["completion_tokens"]:
                raise ValueError(f"Unreconciled paid input/output for {task}/{arm}")
            slot.update(
                calls=1,
                tokens=tokens,
                input=u["prompt_tokens"],
                output=u["completion_tokens"],
                cached_input=u.get("prompt_cache_hit_tokens", 0),
                nanoyuan=amount,
            )
    return slots


def wire_cards(reply):
    request = pilot.read(reply.with_name("request.json"))["payload"]
    material = json.loads(request["wire"]["messages"][-1]["content"])
    if "organization_experience" not in material:
        material = material.get("original", {})
    shown = [c["id"] for c in material.get("organization_experience", [])]
    message = json.dumps(pilot.read(reply)["choices"][0]["message"], ensure_ascii=False)
    return request["request_id"], dict(
        shown=shown, explicitly_named=[i for i in shown if i in message]
    )


def opening_record(task, kind):
    root = pilot.GEN / "openings" / task
    f = root / (kind + ".json")
    if not f.exists():
        return None
    saved = pilot.read(f)
    pk = pilot.packet(task)
    phases = []
    for phase in saved["raw"]["phases"]:
        replies = list((root / kind / phase / "api").glob("*/response.json"))
        if len(replies) != 1:
            raise ValueError(f"Ambiguous opening reply: {task}/{kind}/{phase}")
        msg = pilot.read(replies[0])["choices"][0]["message"]
        tools = msg.get("tool_calls") or []
        findings = []
        if len(tools) == 1 and tools[0]["function"]["name"] == "submit_initial_graph":
            try:
                offered = json.loads(tools[0]["function"]["arguments"])
                pilot.opening.compile_plan(pk, offered)
            except ValidationError as e:
                findings.append(
                    dict(
                        field=list(e.absolute_path),
                        rule=e.validator,
                        limit=e.validator_value if e.validator == "maxLength" else None,
                        actual_length=len(e.instance) if isinstance(e.instance, str) else None,
                    )
                )
            except (ValueError, KeyError, TypeError) as e:
                detail = dict(native_rejection=str(e)[:300])
                if str(e) == "Each obligation needs exactly one accountable package":
                    detail["proposed_scopes"] = [
                        {k: v[k] for k in ("id", "scope", "owner", "product")}
                        for v in offered["packages"]
                    ]
                findings.append(detail)
        else:
            findings.append(dict(native_rejection="Missing unique structured opening"))
        _, cards = wire_cards(replies[0])
        if cards["shown"] != saved["shown"]:
            raise ValueError(f"Opening cards differ from the model request: {task}/{phase}")
        phases.append(
            dict(
                phase=phase,
                findings=findings,
                cards=cards,
                response_sha256=pilot.digest(replies[0]),
            )
        )
    plan = saved["graph"]
    return dict(
        status=saved["status"],
        graph=pilot.identity(plan),
        members=plan["members"],
        packages=plan["packages"],
        relations=plan["relations"],
        schedule=plan["schedule"],
        cards_presented=saved["shown"],
        phases=phases,
        source=pilot.rel(f),
    )


def mechanisms(base):
    ep = base / "episode"
    touches = {r["key"]: r for r in lines(base / "experience.jsonl")}
    exposures = defaultdict(list)
    for reply in sorted((ep / "osa-api").glob("*/response.json")):
        request, cards = wire_cards(reply)
        _, key, phase = request.rsplit(":", 2)
        exposures[key].append(dict(phase=phase, **cards))
    orders_file = ep / "assignment-ledger.json"
    orders = (
        {r["assignment_id"]: r for r in pilot.read(orders_file)} if orders_file.exists() else {}
    )
    stats = Counter()
    decisions = []
    for f in sorted((ep / "decisions").glob("*/decision.json")):
        action = pilot.read(f)
        state = pilot.read(f.with_name("state.json"))
        k = state["decision_key"]
        change = (
            action["status"] == "CHANGE"
            and bool(action.get("completed"))
            and action["version_after"] > action["version_before"]
        )
        shown = touches.get(k, {}).get("shown", [])
        seen = exposures.get(k, [])
        if any(m["shown"] != shown for m in seen):
            raise ValueError(f"Recorded cards differ from actual OSA request: {k}")
        stats["decisions"] += 1
        stats["decisions_with_cards"] += any(m["shown"] for m in seen)
        stats["paid_requests_with_cards"] += sum(bool(m["shown"]) for m in seen)
        stats["decisions_explicitly_naming_card"] += any(m["explicitly_named"] for m in seen)
        stats["status_" + action["status"]] += 1
        stats["changes"] += change
        order = orders.get(k)
        proof = None
        if order:
            formal = [r for r in order["artifacts"] if r.get("new_evidence_sequences")]
            native = [
                r for r in order.get("native_products", []) if r.get("previously_observed") is False
            ]
            prod = bool(formal or native)
            handed = any(r["delivered_at"] for r in formal) or any(r["handoffs"] for r in native)
            adopted = any(r["adoptions"] for r in formal + native)
            verified = any(r["verification_ids"] for r in formal) or any(
                r["verified"] for r in native
            )
            findings = [r["sequence"] for r in order.get("addressed_findings", [])]
            administrative = order.get("administrative_change", False)
            stats.update(
                orders=1,
                substantive_orders=int(not administrative),
                new_product_orders=int(prod),
                handed_orders=int(handed),
                adopted_orders=int(adopted),
                verified_orders=int(verified),
                orders_with_addressed_reports=int(bool(findings)),
            )
            proof = dict(
                producer=order["producer_id"],
                receiver=order["receiver_id"],
                administrative=administrative,
                expected=order["expected"],
                packages=order["work_package_ids"],
                new_product=prod,
                delivered=handed,
                adopted=adopted,
                verified=verified,
                addressed_report_events=findings,
                artifacts=[r["artifact_id"] for r in formal],
                native_patches=[r["patch"] for r in native],
            )
        event = state["project_graph"].get("trigger") or {}
        decisions.append(
            dict(
                key=k,
                opportunity=action["opportunity"],
                status=action["status"],
                source=action.get("disposition_source"),
                trigger=event,
                alternatives_with_operations=sum(
                    bool(c.get("operations")) for c in state["candidates"].values()
                ),
                versions=[action.get("version_before"), action.get("version_after")],
                operations=action.get("completed", []),
                paid_request_cards=seen,
                order=proof,
            )
        )
    findings = list(emitted(ep))
    stats["ada_candidates"] = len(findings)
    kinds = Counter(r["pattern"] for r in findings)
    boundary = ep / "boundary.json"
    activity = Counter()
    members = Counter()
    by_member = defaultdict(Counter)
    refusals = Counter()
    peer_posts = []
    edits = defaultdict(list)
    if boundary.exists():
        b = pilot.read(boundary)
        outcomes = b["outcomes"]
        if b["opportunities"] != len(outcomes):
            raise ValueError("Pilot boundary does not cover all original-start opportunities")
        for i, o in enumerate(outcomes, 1):
            choice = o.get("decision") or {}
            tool = choice.get("action")
            response = o.get("response") or {}
            if not tool:
                continue
            members[o.get("worker_id")] += 1
            if response.get("ok"):
                activity[tool] += 1
                by_member[o["worker_id"]][tool] += 1
                args = choice.get("arguments") or {}
                value = response.get("result") or {}
                if tool in {
                    "replace_file",
                    "write_file",
                    "create_file",
                    "delete_file",
                    "rename_file",
                }:
                    edits[o["worker_id"]].append(dict(step=i, file=args.get("path")))
                if tool == "send_message" and value.get("message_sequence"):
                    peer_posts.append(
                        dict(
                            step=i,
                            sender=o["worker_id"],
                            recipient=args.get("recipient"),
                            event=value["message_sequence"],
                            excerpt=(args.get("body") or "")[:250],
                        )
                    )
            elif response:
                cause = (response.get("error") or {}).get("rejection") or {}
                refusals[cause.get("code", "unclassified")] += 1
        stats["opportunities"] = len(outcomes)
    for d in decisions:
        order = d["order"]
        if not order or not order["addressed_report_events"]:
            continue
        producer, consumer = order["producer"], order["receiver"]
        reports = [p for p in peer_posts if p["event"] in order["addressed_report_events"]]
        if reports:
            first = reports[0]["step"]
            order["informal_followup"] = dict(
                first_report=reports[0],
                consumer_edit_before=next(
                    (v for v in reversed(edits[consumer]) if v["step"] < first), None
                ),
                next_consumer_edit=next((v for v in edits[consumer] if v["step"] > first), None),
                next_reply=next(
                    (
                        p
                        for p in peer_posts
                        if p["sender"] == consumer
                        and p["recipient"] == producer
                        and p["step"] > first
                    ),
                    None,
                ),
            )
    return dict(
        stats=stats,
        decisions=decisions,
        alerts_by_pattern=kinds,
        worker_actions=members,
        accepted_tools_by_member=by_member,
        accepted_tools=activity,
        tool_refusals=refusals,
    )


def branch(task, arm, slots):
    base = pilot.GEN / arm / task
    ep = base / "episode"
    gen = base / "generation-status.json"
    record = pilot.read(gen) if gen.exists() else {}
    startup = None if arm == "K" else "opening-informed" if arm == "OSA-ID-E" else "opening-shared"
    opening = slots[task, startup] if startup else Counter()
    running = slots[task, arm]
    logical = running + opening
    physical = running if arm == "OSA-ID" else logical
    if record and record["logical_tokens"] != logical["tokens"]:
        raise ValueError(f"Team debit differs from provider bill: {task}/{arm}")
    native_costs, _ = collect_calls(ep)
    if record and native_costs["usage"]["total_tokens"] != running["tokens"]:
        raise ValueError(f"Native request receipts differ from provider bill: {task}/{arm}")
    act = ep / "opening-contract.json"
    opening_applied = None
    if act.exists():
        a = pilot.read(act)
        graph = a["receipt"]["after"]
        opening_applied = dict(
            plan=a["plan"],
            origin=a["opening"],
            graph=pilot.identity(graph),
            version=graph["version"],
            members=graph["members"],
            logical_tokens=a["logical_tokens"],
            receipt_sha256=pilot.digest(act),
        )
    closed = ep / "closure/lock.json"
    lock = pilot.read(closed) if closed.exists() else {}
    cleanup = ep / "actor/cleanup.json"
    end = base / "endpoints.json"
    endpoints = pilot.read(end) if end.exists() else {}
    if endpoints and not (lock.get("locked_before_grading") and record.get("status") == "closed"):
        raise ValueError(f"Missing pregrading closure: {task}/{arm}")
    scores = {}
    for name in ("code", "delivery"):
        v = endpoints.get(name, {})
        receipt = v.get("receipt")
        scores[name] = dict(
            status=v.get("status", "unavailable"),
            resolved=v.get("resolved"),
            tree=v.get("tree"),
            patch=v.get("patch"),
            receipt=receipt,
            receipt_sha256=pilot.digest(pilot.ROOT / receipt) if receipt else None,
        )
        if receipt and v.get("status") == "official_report":
            scores[name]["official_tests"] = test_details({"attempts": [v]}, task)
    return dict(
        task=task,
        arm=arm,
        started=(base / "started.json").exists(),
        status=record.get("status", "not_closed"),
        termination=record.get("termination"),
        error=record.get("error"),
        submitted=lock.get("submitted"),
        endpoints=scores,
        candidate_lock_sha256=pilot.digest(closed) if closed.exists() else None,
        actor_cleanup=pilot.read(cleanup) if cleanup.exists() else None,
        logical_usage=logical,
        physical_usage=physical,
        opening=opening_applied,
        role_tokens=native_costs["role_tokens"],
        mechanisms=mechanisms(base),
        source=pilot.rel(base),
    )


def observer_followup(directory, rows):
    result = pilot.read(directory / "results.json")
    reference = pilot.read(directory / "blind-reference.json")["rows"]
    frozen = pilot.read(pilot.ART / "ada/frozen.json")["eligible"]
    admitted_new = {r["key"] for r in frozen}
    announcements = pilot.read(directory / "predictions.json")["announcements"]
    decisions = {(r["task"], r["arm"]): r["mechanisms"]["decisions"] for r in rows}
    counts = Counter()
    positives = []
    verified_new = set()
    for w in result["rows"]:
        if w["label"] != "CONFIRMED":
            continue
        ref = reference[w["id"]]

        # The reference reconciles the finding/layer and anchors. Agreement on other axes is separate.
        def axis(name):
            if ref["provenance"] == "adjudicated":
                return ref["third"][name]
            a, b = ref["first"], ref["second"]
            return a[name] if a and b and a[name] == b[name] else "unknown"

        warranted, seed = axis("intervention_warranted"), axis("seed")
        novel = {
            a["pattern"]
            for a in announcements[w["id"]]
            if a["id"] in w["hits"] and a["pattern"] in admitted_new and seed == "OUTSIDE"
        }
        verified_new.update(novel)
        counts["windows_with_confirmed_new_pattern"] += bool(novel)
        anchors = {int(s[1:]) for s in w["evidence"] if s.startswith("e") and s[1:].isdigit()}
        branch = decisions[w["task"], w["arm"]]
        related = [
            d
            for d in branch
            if w["start"] <= d["opportunity"] <= w["end"]
            and (d["trigger"].get("id") in w["hits"] or d["trigger"].get("step") in anchors)
        ]
        counts["warranted_" + warranted] += 1
        counts["seed_" + seed] += 1
        counts["anchored_active_menus"] += any(d["alternatives_with_operations"] for d in related)
        positives.append(
            dict(
                id=w["id"],
                task=w["task"],
                arm=w["arm"],
                window=[w["start"], w["end"]],
                layer=axis("layer"),
                intervention=warranted,
                seed=seed,
                linked_menus=[d["key"] for d in related if d["alternatives_with_operations"]],
            )
        )
    c = result["counts"]
    return dict(
        **{
            k: result[k]
            for k in (
                "counts",
                "weighted",
                "paired_votes",
                "adjudicated",
                "unavailable",
                "cost_nanoyuan",
            )
        },
        positive_details=positives,
        recall=c["detected"] / c["confirmed"] if c["confirmed"] else None,
        candidate_precision=c["linked_announcements"] / c["announcements"]
        if c["announcements"]
        else None,
        normal_window_false_alert_rate=c["normal_alerted"] / c["normal"] if c["normal"] else None,
        verified_new_patterns=sorted(verified_new),
        confirmed_new_window_fraction=counts["windows_with_confirmed_new_pattern"] / c["confirmed"]
        if c["confirmed"]
        else None,
        blind_reference_sha256=pilot.digest(directory / "blind-reference.json"),
        exploratory=counts,
        menu_interpretation="An anchored menu was observed when the trigger used a cited action or a matching actual alert ID in the focus window. This establishes availability, not independent confirmation of the suitability of a specific change. Fixed arms did not offer OSA menus.",
    )


def summarize():
    protocol = pilot.protocol()
    gate = pilot.DEST / "admission.json"
    if not gate.exists() or pilot.read(gate)["state"] != "dispatch_closed":
        raise ValueError("The task queue is still running")
    slots = billing()
    rows = []
    setups = {}
    planned = protocol["blocks"]
    comparisons = defaultdict(lambda: defaultdict(Counter))
    for b in planned:
        t = b["task"]
        setups[t] = {k: opening_record(t, k) for k in ("shared", "informed")}
        block = {arm: branch(t, arm, slots) for arm in pilot.ARMS}
        rows.extend(block.values())
        observed = [block[a]["opening"] for a in ("OSA-I", "OSA-ID")]
        if all(observed) and any(
            observed[0][k] != observed[1][k] for k in ("plan", "graph", "logical_tokens")
        ):
            raise ValueError(f"Paired openings differ at {t}")
        for a, b_arm in zip(pilot.ARMS, pilot.ARMS[1:]):
            for k in ("code", "delivery"):
                left, right = [block[v]["endpoints"][k]["resolved"] for v in (a, b_arm)]
                cell = {
                    (False, True): "gained",
                    (True, False): "lost",
                    (True, True): "both_pass",
                    (False, False): "both_fail",
                }.get((left, right), "unknown")
                comparisons[a + " to " + b_arm][k][cell] += 1
    groups = {}
    for arm in pilot.ARMS:
        own = [r for r in rows if r["arm"] == arm]
        logical = sum((r["logical_usage"] for r in own), Counter())
        totals = sum((Counter(r["mechanisms"]["stats"]) for r in own), Counter())
        for field in (
            "decisions",
            "changes",
            "orders",
            "substantive_orders",
            "new_product_orders",
            "handed_orders",
            "adopted_orders",
            "verified_orders",
            "ada_candidates",
            "decisions_with_cards",
            "orders_with_addressed_reports",
        ):
            totals.setdefault(field, 0)
        success = sum(r["endpoints"]["delivery"]["resolved"] is True for r in own)
        groups[arm] = dict(
            planned=len(own),
            started=sum(r["started"] for r in own),
            dynamic_enabled=arm in ("OSA-ID", "OSA-ID-E"),
            closed=sum(r["status"] == "closed" for r in own),
            code=sum(r["endpoints"]["code"]["resolved"] is True for r in own),
            code_unknown=sum(r["endpoints"]["code"]["resolved"] is None for r in own),
            submitted=sum(r["submitted"] is True for r in own),
            delivery=success,
            delivery_unknown=sum(r["endpoints"]["delivery"]["resolved"] is None for r in own),
            logical=logical,
            avg_tokens_per_planned=logical["tokens"] / len(own),
            logical_nanoyuan_per_correct_delivery=logical["nanoyuan"] / success
            if success
            else None,
            mechanisms=totals,
        )
    review = sum((v for (_, k), v in slots.items() if k and k.startswith("blind-")), Counter())
    physical = sum((r["physical_usage"] for r in rows), Counter())
    if sum(q["nanoyuan"] for q in slots.values()) != physical["nanoyuan"] + review["nanoyuan"]:
        raise ValueError("Unattributed paid pilot calls")
    opening = pilot.read(pilot.GEN / "blocks" / (planned[0]["task"] + ".json"))["start_paid"]
    funds = pilot.account()
    funds.update(
        start_paid=opening,
        physical_solving=physical,
        blind_review=review,
        unrelated_spend_since_start=funds["paid"]
        - opening
        - physical["nanoyuan"]
        - review["nanoyuan"],
        protected=protocol["protected"],
        spendable_after_reserve=funds["remaining"] - protocol["protected"],
    )
    result = dict(
        version=pilot.VERSION,
        protocol=pilot.digest(pilot.DEST / "protocol.json"),
        groups=groups,
        paired=comparisons,
        ledger=funds,
        openings=setups,
        rows=rows,
    )
    observ = pilot.DEST / "window-review/results.json"
    if observ.exists():
        result["blind_window_review"] = observer_followup(observ.parent, rows)
    return result


if __name__ == "__main__":
    pilot.save(pilot.DEST / "results.json", summarize())
