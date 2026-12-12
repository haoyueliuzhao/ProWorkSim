"""Match physical v308 calls to evidence, choices, versioned actions and delivery."""

from collections import Counter, defaultdict
import re
import fcntl
import json
import sqlite3
import sys
from types import FunctionType
from report_v303 import ROOT, read, summarize
from audit_v306 import metrics, tally, requests
import audit_v307

BASE = "osa-coordination-v308"


def stream(path):
    if path.is_file():
        with path.open() as file:
            for line in file:
                if line.endswith("\n"):
                    yield json.loads(line)


def workers(ep, arm):
    out = []
    for file in (ep / "api").glob("*/request.json"):
        data = read(file)
        w = data["payload"]["wire"]
        if not w.get("tools"):
            continue
        m = data["payload"]["member_id"]
        system = w["messages"][0]["content"]
        role = "Active duties for " + m in system
        view = w["messages"][-1]["content"].startswith("Independent evidence view.")
        assert (role, view) == (
            arm != "A",
            arm != "A",
        ) and "Work on your assigned product" in system
        out.append(
            dict(
                actor=m,
                request=str(file.relative_to(ROOT)),
                time=data["time"],
                role=role,
                view=view,
                tools=audit_v307.signature(w["tools"]),
            )
        )
    return sorted(out, key=lambda x: x["time"])


def contains_field(text, value):
    """An observation may embed a string in serialized JSON, including escaped quotes."""
    return bool(value) and any(
        form in text
        for form in (value, json.dumps(value, ensure_ascii=False)[1:-1], json.dumps(value)[1:-1])
    )


def launch(dest, gen, p):
    records = []
    for iid in p["pilot"]:
        tools = defaultdict(set)
        opening = read(dest / "openings" / (iid + ".json"))
        expected = opening["graph_hash"]
        for arm in p["arms"]:
            ep = gen / arm / iid / "episode"
            rec = read(ep / "opening-contract.json")
            if not rec:
                raise ValueError(f"Workspace pending: {iid}/{arm}")
            assert rec["plan"] == expected
            if opening["status"] == "reused_first_draft":
                assert rec["opening"] == opening["status"]
                assert rec["logical_tokens"] == opening["tokens"]
            first = {}
            for item in workers(ep, arm):
                first.setdefault(item["actor"], item)
            if not all(m in first for m in ("member_001", "member_002")):
                raise ValueError(f"First request pending: {iid}/{arm}")
            for m, i in first.items():
                tools[m].add(i["tools"])
                messages = read(ROOT / i["request"])["payload"]["wire"]["messages"]
                texts = [x["content"] for x in messages if isinstance(x.get("content"), str)]
                # Entire fields only. Some text is inside an encoded JSON object.
                i["opening_fields_matched"] = [
                    k
                    for k, v in opening["fields"].items()
                    if k != "mode" and any(contains_field(text, v) for text in texts)
                ]
            records.append(dict(task=iid, arm=arm, opening=expected, first=first))
        assert all(len(s) == 1 for s in tools.values())
    (dest / "live-inputs.json").write_text(json.dumps(records, indent=2) + "\n")


def coordination(ep, arm, work):
    history = list(stream(ep / "coordination.jsonl"))
    observations = [v["item"] for v in history if v["event"] == "observation"]
    triggers = {e["step"]: e for e in history if e["event"] == "opportunity"}
    final = read(ep.parent / "endpoints.json").get("code", {}).get("source_reference")
    by_key = {}
    for f in (ep / "osa-api").glob("*/request.json"):
        z = read(f)["payload"]
        if z["request_id"].endswith(":draft"):
            wire = z["wire"]
            data = json.loads(wire["messages"][-1]["content"])
            packet = data["project"]["trigger"]["coordination"]
            by_key[z["request_id"].split(":")[-2]] = [v["id"] for v in packet["latest"]]
    if arm != "C" and by_key:
        raise ValueError("Unexpected active coordination")
    responses = {}
    for e in stream(ep / "runtime/experience.jsonl"):
        if e["kind"] == "model_response":
            v = e["payload"]
            responses[v["service_completion_id"]] = int(v["opportunity_id"].rsplit("-", 1)[1])
    visible = {}
    for w in workers(ep, arm):
        f = ROOT / w["request"]
        visible[w["request"]] = (
            w["actor"],
            [
                s["content"]
                for s in read(f)["payload"]["wire"]["messages"]
                if s["role"] == "user" and isinstance(s.get("content"), str)
            ],
            responses.get(read(f.parent / "http_response.raw")["id"]),
        )
    # Original result rows are kept alongside the derived presentation link.
    for x in observations:
        if x["kind"] == "test":
            x["final_signer_source_match"] = bool(final and x["source"] == final)
        if x["kind"] == "claim":
            for a in work["actions"]:
                if a.get("message_sequence") == x["message"] and a.get("first_visible"):
                    x["first_matched_response"] = visible[a["first_visible"]][2]
                    break
    decisions = []
    for f in sorted((ep / "decisions").glob("*/decision.json")):
        z = read(f)
        state = read(f.parent / "state.json")
        proposal = read(f.parent / "proposal.json")
        key = state["decision_key"]
        actor = (proposal.get("current_path") or {}).get("actor")
        action = (proposal.get("current_path") or {}).get("next_action")
        presented = [
            s
            for m, txt, s in visible.values()
            if m == actor
            and s is not None
            and s > z["opportunity"]
            and any(key in t and contains_field(t, action) for t in txt)
        ]
        ids = by_key.get(key, [])
        named = [i for i in ids if re.search(r"\b" + i + r"\b", json.dumps(proposal))]
        chosen = state["candidates"].get(proposal.get("choice"), {})
        decisions.append(
            dict(
                step=z["opportunity"],
                trigger=triggers.get(z["opportunity"]),
                submitted_to_model=ids,
                cited_ids=named,
                available=len(state["candidates"]),
                initial=z.get("initial_choice"),
                final=z["status"],
                decision_source=z.get("disposition_source"),
                fallback=z.get("fallback_stage"),
                actual_graph_change=z["status"] == "CHANGE"
                and z.get("version_after") != z.get("version_before"),
                operations=z.get("completed", []),
                producer=chosen.get("producer"),
                receiver=chosen.get("consumer"),
                proposed_next=proposal.get("current_path"),
                reevaluate=proposal.get("reevaluate"),
                matched_advice=presented,
                tokens=z["tokens"],
            )
        )
    return dict(
        observations=observations,
        decisions=decisions,
        unassessed_opportunities=sorted(set(triggers) - {x["step"] for x in decisions}),
    )


def arm_counts(rows):
    # An interrupted tree can have a diagnostic score, not a normal outcome.
    closed = [r for r in rows if r["status"] == "closed"]
    known = [r for r in closed if type(r["code"]) is bool and type(r["delivery"]) is bool]
    return dict(
        planned=len(rows),
        closed=len(closed),
        code=sum(r["code"] is True for r in closed),
        delivery=sum(r["delivery"] is True for r in closed),
        unknown=len(rows) - len(known),
        generation_unknown=sum(r["status"] == "technical_unknown" for r in rows),
        diagnostic_scores=sum(type(r.get("diagnostic_only", {}).get("code")) is bool for r in rows),
        tokens_excluding_common=sum(r["new_tokens"] for r in rows),
        decisions=Counter(
            s["final"] for r in rows for s in r.get("coordination", {}).get("decisions", [])
        ),
    )


def main(name, command):
    dest = ROOT / "artifacts" / name
    gen = ROOT / "runs/coding-baselines-25-20261130/generation" / name
    p = read(dest / "protocol.json")
    if command == "initial":
        return launch(dest, gen, p)
    if command == "after-queue":
        lock = (ROOT / p["ledger"]).parent / "queue.lock" if name == BASE else gen / "queue.lock"
        with lock.open("r") as f:
            fcntl.flock(f, fcntl.LOCK_SH)
            if not (dest / "queue.json").exists():
                raise RuntimeError("No terminal queue record")
    data = summarize(name, "coordination")
    if name != BASE:
        parent = dest.with_name(BASE)
        data["environment"] = read(parent / "controls.json")
        data["control_source"] = str((parent / "controls.json").relative_to(ROOT))
    with sqlite3.connect((ROOT / p["ledger"]).as_uri() + "?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        ledger = {
            r["id"]: r
            for r in db.execute(
                "select * from calls where status='settled' and arm in (?,?,?,?)",
                tuple(name + "-" + suffix for suffix in ("A", "B", "C", "shared-opening")),
            )
        }
    seen = set()
    data["planning"] = {}
    for iid in p["pilot"]:
        graph = read(dest / "openings" / (iid + ".json"))
        if not graph:
            continue
        billed = [
            v for v in ledger.values() if v["task"] == iid and v["arm"].endswith("-shared-opening")
        ]
        data["planning"][iid] = dict(
            logical_tokens=graph["tokens"],
            cash_nanoyuan=sum(v["amount"] for v in billed),
            status=graph["status"],
        )
        seen.update(v["id"] for v in billed)
    events = FunctionType(audit_v307.events.__code__, {**vars(audit_v307), "wires": workers})
    for row in data["rows"]:
        if row["status"] != "closed":
            if row["status"] == "technical_unknown":
                row["diagnostic_only"] = dict(code=row["code"], delivery=row["delivery"])
                row.update(code=None, delivery=None)
            continue
        root = ROOT / row["source"]
        ep = root / "episode"
        bill = list(requests(root, dict(arm=row["arm"], task=row["task"]), ledger, seen))
        assert metrics(bill)["total"] == row["new_tokens"]
        logical = row["new_tokens"] + data["planning"][row["task"]]["logical_tokens"]
        assert logical <= p["team_tokens"]
        work = events(ep, bill)
        row.update(
            including_shared_plan_tokens=logical,
            by_part=tally(bill, "part"),
            by_category=tally(bill, "category"),
            work=work,
            coordination=coordination(ep, row["arm"], work),
            evidence_utilization=None,
            review="Pending semantic review of valid, nonduplicated peer contributions and attributable downstream actions.",
        )
    data["batch_nanoyuan"] = sum(v["amount"] for v in ledger.values())
    data["complete"] = all(
        r["status"] == "closed" and type(r["code"]) is bool and type(r["delivery"]) is bool
        for r in data["rows"]
    )
    data["by_arm"] = {}
    for arm in p["arms"]:
        rr = [r for r in data["rows"] if r["arm"] == arm]
        data["by_arm"][arm] = arm_counts(rr)
    if data["complete"]:
        assert seen == set(ledger)
    target = (dest if data["complete"] else gen) / "results.json"
    target.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    print(target, data["by_arm"])


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "status")
