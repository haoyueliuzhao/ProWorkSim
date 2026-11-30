"""Prefix-only observation replay, with outcomes joined only after each task's replay."""

import json
from pathlib import Path
from statistics import quantiles
from proworksim.software_osa_coverage import Progress, ROLES

ROOT = Path(__file__).resolve().parents[2]
RUN = ROOT / "runs/coding-baselines-25-20261130/generation/osa-closeout25-v1/OSA-closeout"
OUT = ROOT / "artifacts/osa-coverage-v1"
read = lambda p: json.loads(p.read_bytes())
tasks = read(ROOT / "artifacts/coding-baselines-25-20261130/osa-retest.json")["rows"]
rows = []
gaps = []
for task in tasks:
    iid = task["instance_id"]
    ep = RUN / iid / "episode"
    progress = Progress()
    states = {int(p.parent.name): read(p) for p in ep.glob("decisions/*/state.json")}
    physical = {}
    for req in ep.glob("osa-api/*/request.json"):
        payload = read(req)["payload"]
        state = json.loads(payload["wire"]["messages"][1]["content"])
        physical[state["decision_key"]] = state
    for step, state in states.items():
        assert state == physical[state["decision_key"]], (iid, step)
    decisions = read(ep / "result.json")["decisions"]
    outcomes = read(ep / "boundary.json")["outcomes"]
    sites = []
    for step, o in enumerate(outcomes, 1):
        previous = progress.last_progress
        progress.observe(step, o)
        if previous != progress.last_progress:
            gaps.append(step - previous)
        state = states.get(step)
        decision = next((d for d in decisions if d["opportunity"] == step), None)
        if step != progress.first_edit and not state:
            continue
        candidates = (state or {}).get("candidates", {})
        sites.append(
            dict(
                step=step,
                public_issue_title=task["requirements"][0]["exact_public_quote"],
                occasion="first_changed_version"
                if step == progress.first_edit
                else "original_dispatch",
                progress=progress.public(step),
                actual_input_keys=list((state or {}).get("project_graph", {})),
                candidates=len(candidates),
                specialized_roles=sorted(
                    {
                        op.get("role")
                        for c in candidates.values()
                        for op in c["operations"]
                        if op.get("role") in ROLES
                    }
                ),
                decision=(decision or {}).get("status"),
                operations=(decision or {}).get("completed", []),
                state_path=str((ep / "decisions" / f"{step:04d}" / "state.json").relative_to(ROOT))
                if state
                else None,
            )
        )
    rows.append(
        dict(
            instance=iid,
            opportunities=len(outcomes),
            sites=sites,
            decisions=len(decisions),
            changes=sum(x["status"] == "CHANGE" for x in decisions),
            first_edit=progress.first_edit,
            last_activity=progress.public(len(outcomes)),
            checkpoint=(ep / "checkpoint/manifest.json").exists(),
        )
    )
# Post-hoc outcome table is not importable by online policy.
audit = read(ROOT / "artifacts/coding-baselines-25-20261130/osa-closeout25-final-audit.json")
for row in rows:
    end = next(x for x in audit["rows"] if x["instance"] == row["instance"])
    row.update(code=end["code"], delivery=end["delivery"], termination=end["termination"])
    # Classify observable pipeline gaps, not the unknowable best alternative action.
    row["finding"] = (
        "E2"
        if not row["decisions"] and row["first_edit"]
        else "E3"
        if not row["code"]
        and any(s["decision"] and "coverage" not in s["actual_input_keys"] for s in row["sites"])
        else "R6"
        if row["code"] and not row["delivery"]
        else "no_demonstrated_miss"
    )
    if row["instance"] in {"pylint-dev__pylint-4661", "pydata__xarray-3993"}:
        row["finding"] = "E1_exact_hidden_expectation"
    if row["instance"] == "sphinx-doc__sphinx-8621":
        row["finding"] = "E6_version_specific_verification"
    if row["instance"] == "sphinx-doc__sphinx-9230":
        row["finding"] = "R6_ready_to_submit_worker_selected_handoff"
    if row["instance"] == "psf__requests-2317":
        row["secondary_finding"] = "E4_at_both_actual_sites_empty_menu"
    ep = RUN / row["instance"] / "episode"
    outcomes = read(ep / "boundary.json")["outcomes"]
    for j, site in enumerate(row["sites"]):
        if not site["operations"]:
            continue
        stop = next((s["step"] for s in row["sites"][j + 1 :] if s["decision"]), len(outcomes))

        def action(o):
            return (o.get("decision") or {}).get("action")

        seq = outcomes[site["step"] : stop]
        site["execution_after_activation"] = [
            dict(
                step=n,
                actor=o.get("worker_id"),
                action=action(o),
                accepted=(o.get("response") or {}).get("ok"),
                version=((o.get("response") or {}).get("result") or {}).get("source_reference"),
            )
            for n, o in enumerate(seq, site["step"] + 1)
            if action(o)
            in {
                "send_message",
                "read_work_event",
                "run_tests",
                "fix_patch",
                "handoff_patch",
                "integrate_patch",
                "complete_evidence",
                "org_review_patch",
            }
        ]
    if row["instance"] == "mwaskom__seaborn-3187":
        row["secondary_finding"] = "E6_no_published_version_for_assigned_reviewer"
    outcomes_after_change = [s for s in row["sites"] if s["operations"]]
    linked = []
    for site in outcomes_after_change:
        producer = next((o["member"] for o in site["operations"] if o["operation"] == "TURN"), None)
        for event in site["execution_after_activation"]:
            if (
                event["action"] != "send_message"
                or event["actor"] != producer
                or not event["accepted"]
            ):
                continue
            n = event["step"]
            o = outcomes[n - 1]
            seq = o["response"]["result"].get("message_sequence")
            args = o["decision"]["arguments"]
            recipient = args.get("recipient")
            reads = [
                k
                for k, next_o in enumerate(outcomes[n:], n + 1)
                if next_o["worker_id"] == recipient
                and (next_o.get("decision") or {}).get("action") == "read_work_event"
                and next_o["decision"]["arguments"].get("sequence") == seq
                and (next_o.get("response") or {}).get("ok")
            ]
            linked.append(
                dict(
                    sender=producer,
                    recipient=recipient,
                    sequence=seq,
                    step=n,
                    read_steps=reads,
                    observation="addressed message delivered; exact event read if listed; content adoption unknown",
                )
            )
    row["linked_messages"] = linked
    row["adoption"] = "not_adjudicated"
quantile = quantiles(gaps, n=100, method="inclusive")[94]
summary = dict(
    tasks=len(rows),
    decisions=sum(x["decisions"] for x in rows),
    changed_tasks=sum(bool(x["changes"]) for x in rows),
    decisions_by_task=sum(bool(x["decisions"]) for x in rows),
    change_events=sum(x["changes"] for x in rows),
    failures_without_change=sum(not x["code"] and not x["changes"] for x in rows),
    inter_activity_p95=quantile,
    stall_pilot_gap=max(2, int(quantile) + 1),
    states=sum(len(x["sites"]) for x in rows),
)
OUT.mkdir(exist_ok=True)
(OUT / "coverage-audit.json").write_text(
    json.dumps(dict(summary=summary, rows=rows), indent=2) + "\n"
)
print(summary)
