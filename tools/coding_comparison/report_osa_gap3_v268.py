"""Check how the v268 coordination mechanisms were used during the three scored runs."""

from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from audit_gap3_trajectories_v267 import message_contains
from run_osa_gap3_v268 import ART, GEN, ARM, ROOT, previous
from proworksim.software_context_builder_v230 import identity
from proworksim.software_organization_world_v211 import EDIT_TOOLS

read, save = previous.read, previous.save


def member_requests(ep, outcomes):
    manifests = {
        m["request_id"]: m
        for f in (ep / "telemetry/worker").glob("*/manifest.json")
        if (m := read(f)).get("request_id")
    }
    by_id = {}
    for reply in (ep / "api").glob("*/response.json"):
        payload = read(reply.with_name("request.json"))["payload"]
        if payload["usage_id"] != "agent":
            continue
        rid, who, wire = payload["request_id"], payload["member_id"], payload["wire"]
        m = manifests[rid]
        step = int(m["opportunity"].rsplit("-", 1)[1])
        assert (
            m["shown_wire"] == identity(wire)
            and who == m["actor"] == outcomes[step - 1]["worker_id"]
        )
        assert rid not in by_id
        by_id[rid] = dict(who=who, wire=wire, tools={t["function"]["name"] for t in wire["tools"]})
    return by_id


def evidence(row):
    ep = ROOT / row["episode"]
    boundary = read(ep / "boundary.json")
    outcomes = boundary["outcomes"]
    requests = member_requests(ep, outcomes)
    state = read(ep / "prepared/world/control/state.json")
    sw = state["projects"]["SOFTWARE27"]["software"]
    events = state["software_events"]
    ctl = sw["membership_v247"]["contract_v262"]
    actual = read(ep / "result.json")["decisions"]
    members = {}
    for who in sorted({w["who"] for w in requests.values()}):
        actions = [w for w in requests.values() if w["who"] == who]
        edits = [
            {
                "step": step,
                "tool": o["decision"]["action"],
                "path": o["decision"]["arguments"].get("path"),
            }
            for step, o in enumerate(outcomes, 1)
            if o["worker_id"] == who
            and (o.get("response") or {}).get("ok")
            and (o.get("decision") or {}).get("action") in EDIT_TOOLS
        ]
        members[who] = dict(
            requests=len(actions),
            offered_edit=sum(bool(EDIT_TOOLS.intersection(w["tools"])) for w in actions),
            accepted_edits=edits,
            tokens=row["usage"]["role_tokens"].get("agent:" + who, 0),
        )
    delivered = {
        e["sequence"]: e
        for e in events
        if e["kind"] in {"work_message", "handoff"}
        and e.get("recipient")
        and (e.get("body") or e.get("message"))
    }
    presented, notices = set(), set()
    for rid, ack in ctl.get("request_presentations", {}).items():
        wire = requests[rid]
        assert wire["who"] == ack["actor"]
        for seq in ack["messages"]:
            e = delivered[seq]
            assert e["recipient"] == wire["who"] and message_contains(
                wire["wire"], e.get("body") or e["message"]
            )
            presented.add(seq)
        for key in ack["advice"]:
            advice = ctl["patch_journal"][key]["worker_advice"]
            assert advice["actor"] == wire["who"] and message_contains(
                wire["wire"], advice["next_action"]
            )
            notices.add(key)
    scopes = {
        q["id"]: {
            k: q.get(k)
            for k in ("id", "status", "file_scope", "owner_confirmation_required", "decision_key")
        }
        for q in ctl["requests"].values()
        if q.get("file_scope")
    }
    for decision in actual:
        folder = ep / "decisions" / f"{decision['opportunity']:04d}"
        state = read(folder / "state.json")
        for q in scopes.values():
            if q["decision_key"] != state["decision_key"]:
                continue
            offers = [
                k
                for k, c in state["candidates"].items()
                if any(
                    op["operation"] == "SCOPE_WORK" and op["request"] == q["id"]
                    for op in c["operations"]
                )
            ]
            draft = read(folder / "assessment.json")[0].get("reply") or {}
            q.update(
                step=decision["opportunity"],
                offered=bool(offers),
                draft_selected_offer=draft.get("choice") in offers,
                disposition=decision["status"],
                fallback_stage=decision.get("fallback_stage"),
            )
    observed = Counter(
        value
        for f in (ep / "public-test-rpc").glob("*/response.json")
        if (value := read(f)["execution"].get("test_evidence", {}).get("observer_sha256"))
    )
    tests = [
        {
            k: t.get(k)
            for k in (
                "test_sequence",
                "worker_id",
                "source_reference",
                "tree_hash",
                "patch_id",
                "execution_status",
                "executed_case_count",
                "case_evidence",
                "selection",
                "behavior_evidence",
                "semantic_status",
            )
        }
        for t in ctl["tests"].values()
    ]
    return dict(
        task=row["task"],
        opportunities=len(outcomes),
        termination=row["termination"],
        members=members,
        policy_outcomes=dict(Counter(d["status"] for d in actual)),
        policy_paths=[
            {
                k: d.get(k)
                for k in (
                    "opportunity",
                    "status",
                    "initial_choice",
                    "disposition_source",
                    "fallback_stage",
                )
            }
            for d in actual
        ],
        granted_file_scopes=[
            o
            for d in actual
            if d["status"] == "CHANGE"
            for o in d.get("completed", [])
            if o["operation"] == "SCOPE_WORK"
        ],
        scope_requests=list(scopes.values()),
        addressed_messages=len(delivered),
        full_text_presented=len(presented),
        missing_presentations=sorted(delivered.keys() - presented),
        keep_advice_issued=sum(bool(j.get("worker_advice")) for j in ctl["patch_journal"].values()),
        keep_advice_presented=len(notices),
        public_tests=tests,
        admitted_observer=read(ep / "actor/ready.json")["public_test_files_sha256"][
            "public_test_evidence_sha256"
        ],
        executed_observers=observed,
        work_products=row["products"],
        remaining_tokens=5_000_000 - row["usage"]["usage"].get("total_tokens", 0),
        closing_steps=[
            dict(
                step=n,
                actor=o["worker_id"],
                status=o["status"],
                tool=(o.get("decision") or {}).get("action"),
            )
            for n, o in list(enumerate(outcomes, 1))[-6:]
        ],
        source_files={
            name: str(path.relative_to(ROOT))
            for name, path in {
                "boundary": ep / "boundary.json",
                "organization": ep / "assignment-ledger.json",
                "state": ep / "prepared/world/control/state.json",
                "endpoints": GEN / ARM / row["task"] / "endpoints.json",
            }.items()
        },
    )


if __name__ == "__main__":
    results = read(ART / "results.json")
    rows = [
        evidence(row)
        if row["generation"] == "closed"
        else dict(task=row["task"], generation=row["generation"], error=row["error"])
        for row in results["rows"]
    ]
    save(
        ART / "mechanisms.json",
        dict(
            source_results_sha256=previous.digest(ART / "results.json"),
            rows=rows,
            method="Count original settled member requests and verify each recorded presentation against the recipient's actual input. A presented message is not evidence of adoption.",
        ),
    )
