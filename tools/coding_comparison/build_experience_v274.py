"""Extract typed facts independently from archived organization records; split before using outcomes."""

from collections import Counter
from pathlib import Path
import sys

from prepare_initial_panel_v266 import ROOT, read, save
from prepare_experience_panel_v275 import CASES

sys.path.insert(0, str(ROOT / "src"))
from proworksim.software_organization_experience import context, identity, lifecycle_counts

ART = ROOT / "artifacts/osa-experience-v274"
BATCHES = (
    "osa-full25-v265",
    "osa-initial-v266",
    "osa-gap3-v267",
    "osa-gap3-v268",
    "osa-gap2-v269",
    "osa-seaborn-v270",
    "osa-remaining9-v271",
)
EXCLUDED = {iid for iid, _, _ in CASES}


def observations():
    entries = []
    traces = {}

    def add(
        task,
        stage,
        phase,
        path,
        pointer,
        signals,
        families,
        facts,
        ops,
        versions,
        case_outcome,
        yield_evidence=None,
    ):
        path = Path(path)
        src = str(path.relative_to(ROOT) if path.is_absolute() else path)
        ref = identity([task, stage, src, pointer])[:20]
        entries.append(
            dict(
                ref=ref,
                task=task,
                stage=stage,
                phase=phase,
                source=src,
                pointer=pointer,
                signals=sorted(set(signals)),
                families=sorted(set(families)),
                facts=sorted(set(facts)),
                operations=sorted(set(ops)),
                graph_versions=versions,
                outcome_ref=case_outcome,
                impact_on_task_unknown=True,
                product_evidence=yield_evidence or {},
            )
        )

    def endpoint(r, k):
        e = r["endpoints"][k]
        return e.get("resolved") if isinstance(e, dict) else e

    for batch in BATCHES:
        f = ROOT / "artifacts" / batch / "results.json"
        audit = (
            {t["task"]: t for t in read(f.with_name("organization-audit.json"))["tasks"]}
            if batch == BATCHES[0]
            else {}
        )
        for ix, r in enumerate(read(f)["rows"]):
            task = r["task"]
            if task in EXCLUDED:
                raise ValueError("Prospective task in experience source")
            detail = audit.get(task, {})
            ep = ROOT / (r.get("episode") or detail["episode"])
            run_id = identity(str(ep.relative_to(ROOT)))[:20]
            u = r.get("physical") or (r.get("usage") or {}).get("usage", {})
            traces[run_id] = dict(
                task=task,
                batch=batch,
                arm=r.get("arm", ep.parents[1].name),
                code=endpoint(r, "code"),
                delivery=endpoint(r, "delivery"),
                tokens=r.get("logical_tokens") or u.get("tokens", u.get("total_tokens")),
                actual_generation_nanoyuan=u.get("nanoyuan", u.get("peak_cost_nanoyuan")),
                calls=u.get("calls"),
                wall_seconds=r.get("wall_seconds")
                or (r["ended"] - r["began"] if isinstance(r.get("ended"), (float, int)) else None),
                source=str(f.relative_to(ROOT)),
                row=ix,
                episode=str(ep.relative_to(ROOT)),
            )
            result = traces[run_id]
            late = ["submitted"] if r.get("submitted") is True else []
            if result["delivery"] is False:
                late.append("settled_without_delivery")
            op = ep / "opening.json"
            if op.is_file():
                o = read(op)
                packet = read(ROOT / "artifacts/osa-initial-v266/inputs" / (task + ".json"))
                add(
                    task,
                    batch,
                    "opening",
                    op,
                    "",
                    context(packet, opening=True),
                    ["initial_graph"],
                    (["graph_activated"] if o["operations"] else ["recorded_keep"]),
                    [x["operation"] for x in o["operations"]],
                    [o["before"]["version"], o["after"]["version"]],
                    run_id,
                )
            changes = {
                c.get("decision", c.get("key")): c
                for c in (detail.get("changes") or r.get("change_evidence") or [])
            }
            ledger = {
                a["assignment_id"]: a
                for a in (
                    read(ep / "assignment-ledger.json")
                    if (ep / "assignment-ledger.json").is_file()
                    else []
                )
            }
            for p in sorted((ep / "decisions").glob("*/decision.json")):
                d = read(p)
                if not p.with_name("state.json").exists():
                    continue
                s = read(p.with_name("state.json"))
                sig = context(s)
                key = s["decision_key"]
                if d.get("key", key) != key:
                    raise ValueError("decision/state mismatch")
                facts = []
                fam = ["anomaly_response"]
                ops = [x["operation"] for x in d.get("completed", [])]
                if d["status"] == "KEEP":
                    facts.append("recorded_keep")
                if d["status"] == "CHANGE" and ops:
                    facts.extend(["recorded_change", "graph_activated"])
                if "public_test" in sig or "VERIFY" in ops:
                    fam.append("verification")
                if (
                    set(ops) & {"JOIN", "PAUSE", "RESUME", "RETIRE", "TURN"}
                    or "trigger_workload" in sig
                ):
                    fam.append("personnel")
                if "LINK" in ops or "handoff_available" in sig:
                    fam.append("handoff")
                c = changes.get(key, {})
                a = ledger.get(key)
                products = []
                if c:
                    fact = c.get("product_receipt", c.get("evidence", {}))
                    if fact:
                        products.append(fact)
                    if c.get("first_action") or c.get("first"):
                        facts.append("opportunity_taken")
                if a:
                    products += a.get("artifacts", [])
                evidence = {}
                for key in ("formed", "adopted", "validated"):
                    if any(item.get(key) is True for item in products):
                        facts.append("verified" if key == "validated" else key)
                if c or a:
                    evidence = dict(
                        order=key,
                        observer="historical version; absence means no recorded product within the recorder window",
                    )
                    if "formed" not in facts:
                        facts.append("tracked_no_product")
                if not facts and p.with_name("proposal.json").is_file():
                    facts.append("proposal_only")
                add(
                    task,
                    batch,
                    "dynamic",
                    p,
                    "",
                    sig,
                    fam,
                    facts,
                    ops,
                    [d.get("version_before"), d.get("version_after")],
                    run_id,
                    evidence,
                )
            # End-of-run facts are kept apart from information available when a decision was taken.
            if late:
                add(task, batch, "outcome", f, f"rows/{ix}", [], ["handoff"], late, [], [], run_id)
    paired = ROOT / "artifacts/software-benchmark-v244/midtask15-r1/results.json"
    for i, r in enumerate(read(paired)["rows"]):
        task = r["instance"]
        if task in EXCLUDED:
            raise ValueError(task)
        for arm in ("KEEP", "OSA"):
            item = r[arm]
            if item.get("status") != "closed":
                continue
            ref = identity([task, "v244", arm])[:20]
            signals = ["multi_member", "open_obligation"] if item.get("member_actions") else []
            facts = (
                ["recorded_change"]
                if item.get("changed")
                else ["recorded_keep"]
                if arm == "KEEP"
                else []
            )
            traces[ref] = dict(
                task=task,
                batch="v244",
                arm=arm,
                code=item["scores"]["code"].get("resolved"),
                delivery=item["scores"]["delivery"].get("resolved"),
                tokens=item.get("logical_including_osa"),
                actual_generation_nanoyuan=None,
                calls=None,
                wall_seconds=None,
                source=str(paired.relative_to(ROOT)),
                row=i,
                checkpoint=r["checkpoint"],
            )
            add(
                task,
                "v244",
                "paired_endpoint",
                paired,
                f"rows/{i}/{arm}",
                signals,
                ["anomaly_response"],
                facts,
                [],
                [],
                ref,
            )
    # SDK ground truth calibrates extraction; it cannot imply a real worker would take the same action.
    p = ROOT / "artifacts/software-benchmark-v247/sdk-admission-r1/results.json"
    sdk = read(p)
    if (
        sdk["retirement_stops_dispatch"]
        and sdk["recipient_integrated"]
        and "handoff_patch" in sdk["third_steps"]
    ):
        add(
            "sdk-staff-control",
            "v247",
            "scripted_control",
            p,
            "",
            ["multi_member", "handoff_available"],
            ["personnel", "handoff"],
            ["retired_after_handoff", "receipt_handoff", "adopted"],
            ["RETIRE", "LINK"],
            [],
            None,
        )
    p = ROOT / "artifacts/osa-closeout-v272/workflow.json"
    for task, c in read(p)["controls"].items():
        if c.get("scheduled_and_presented"):
            steps = c["scheduled_and_presented"]
            if steps[-1]["receipt"].get("delivery_id"):
                add(
                    task,
                    "v272",
                    "scripted_control",
                    p,
                    "controls/" + task,
                    ["multi_member", "handoff_available"],
                    ["verification", "handoff"],
                    ["reviewed_exact", "receipt_handoff", "submitted"],
                    ["LINK", "VERIFY"],
                    [],
                    None,
                )
    return entries, traces


def build():
    events, runs = observations()
    tasks = sorted(
        {c["task"] for c in events if c["phase"] != "scripted_control"},
        key=lambda t: identity(["v274-task-split", t]),
    )
    opening = {c["task"] for c in events if c["phase"] == "opening"}
    hold = set(
        [t for t in tasks if t in opening][:2]
        + [t for t in tasks if t not in opening][: max(1, len(tasks) // 5) - 2]
    )
    for c in events:
        c["split"] = (
            "control"
            if c["phase"] == "scripted_control"
            else "holdout"
            if c["task"] in hold
            else "train"
        )
    assert len({c["ref"] for c in events}) == len(events) and not (set(tasks) & EXCLUDED)
    data = dict(
        records=events,
        runs=runs,
        train_tasks=sorted(set(tasks) - hold),
        holdout_tasks=sorted(hold),
        excluded_development=sorted(EXCLUDED),
        splitting="task identity hash, stratified to retain two tasks with opening receipts before any paid extraction; no whole-task worker outcomes in retrieval",
    )
    path = ART / "evidence.json"
    if (ART / "protocol.json").exists() and path.exists() and read(path) != data:
        raise ValueError("Frozen evidence changed")
    save(path, data)
    save(
        ART / "inventory.json",
        dict(
            evidence_digest=identity(data),
            records=len(events),
            runs=len(runs),
            tasks=len(tasks),
            train_tasks=len(tasks) - len(hold),
            holdout_tasks=len(hold),
            phases=dict(Counter(c["phase"] for c in events)),
            split=dict(Counter(c["split"] for c in events)),
            families=dict(Counter(f for c in events for f in c["families"])),
            facts=lifecycle_counts(events),
            delivered=dict(Counter(str(r["delivery"]) for r in runs.values())),
            evidence_policy="Graph transitions and recorded receipts are E1. Subsequent outcomes do not establish causal contribution. Agent proposals alone are E3. Scripted cases are segregated.",
        ),
    )
    return data


if __name__ == "__main__":
    build()
