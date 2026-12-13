"""Separate public checks and signed adoption from evidence requiring judgement."""

from collections import Counter, defaultdict
from pathlib import Path
import json, sqlite3, sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_windows_v314 as base
from run_windows_v314 import old, GEN, DEST, CASH, CONTROLS, ARMS, TASKS, V, TEAM, ctx
from final_audit_v308 import chronology, usage
from audit_team_v311 import evidence
from audit_v308 import stream
from audit_effects_v310 import products
from report_v303 import read


def inspect(row, folder):
    ep = folder / "episode"
    trace = chronology(ep)
    row["timeline"] = trace
    row["claims"] = list(evidence(row, ep))
    row["artifacts"] = products(row)
    row["actions"] = [
        dict(step=g["opportunity"], **g["evidence"]["details"])
        for g in stream(ep / "graph-history.jsonl")
        if g["reason"] == "worker"
    ]
    contract = read(ep / "control.json")
    if contract:
        row["prescribed"] = contract
    fork = read(ep / "fork.json")
    if fork:
        assert fork["proof"]["prefix_tokens"] == row["logical_tokens"] - row["provider"].get(
            "tokens", 0
        )
        assert fork["proof"]["prefix_recharged"] is False
        row["restored_graph"] = old.identity(fork["graph"])
        assert (
            row["restored_graph"]
            == read(GEN / base.PREFIX / row["task"] / "episode/boundary-v314.json")["graph_hash"]
        )
        row["restored"] = fork["proof"]["checkpoint_identity"]
        assert row["restored"] == row["manifest"]
    if row["arm"] in ARMS and row["status"] == "closed":
        assert fork and row["logical_tokens"] <= TEAM
    checks = [e for e in trace if "passed" in e]
    row["checks"] = len(checks)
    row["exact_repeats"] = len(checks) - len(
        {old.identity([e["who"], e["source"], e["selection"]]) for e in checks}
    )
    row["peer_tests"] = [e["at"] for e in checks if e["who"] != ctx.SIGNER]
    signatures = defaultdict(set)
    control_requests = Counter()
    flags = Counter()
    for f in (ep / "api").glob("*/request.json"):
        x = read(f)["payload"]
        w = x["wire"]
        msgs = w["messages"]
        if ctx.LEGACY in str([m["content"] for m in msgs if m["role"] in ("system", "user")]):
            flags["legacy"] += 1
        if not w.get("tools"):
            continue
        member = x["member_id"]
        signatures[member].add(old.identity(msgs[0]["content"]))
        c = json.loads(msgs[-1]["content"])
        if (ctx.COMPLEMENT in msgs[0]["content"]) != (row["arm"] in ["B", "D"]):
            flags["prompt"] += 1
        if ("evidence_view" in c["task_context"]) != (row["arm"] in ["C", "D"]):
            flags["context"] += 1
        if contract and "receipt" in contract:
            # Verify the wire seen by the workers, independently of scheduling.
            control_requests[member] += 1
            if c["organization_context"] != ctx.organization(contract["after"], member):
                flags["stale_control_view"] += 1
        if c["organization_context"]["member"] != member:
            flags["identity"] += 1
        for p in c["organization_context"]["work_packages"]:
            if (
                p["expected_product"].startswith(("verification:", "diagnosis:", "confirmation:"))
                and "implement" in p["duties"]
            ):
                flags["contradiction"] += 1
    if row["arm"] in ARMS and row["status"] == "closed":
        if not signatures or any(len(v) > 1 for v in signatures.values()):
            flags["system_changed_or_missing"] += 1
    if contract and "receipt" in contract:
        actor = contract["producer"]
        row["requests_by_member"] = dict(sorted(control_requests.items()))
        row["control_acted"] = any(q["member"] == actor and q["ok"] for q in row["actions"])
        row["control_verified"] = (
            contract["receipt"]["status"] == "CHANGE"
            and row["status"] == "control_window"
            and control_requests[actor] > 0
            and row["control_acted"]
            and not flags
        )
    row["system_versions"] = {k: len(v) for k, v in signatures.items()}
    row["flags"] = flags
    row["profile"] = dict(
        delivered=sum(m["presented"] is not None for m in row["claims"]),
        integrated=any(e["tool"] == "integrate_patch" for e in trace),
        signed_peer_product=bool(row["artifacts"]["adopted"]),
        submitted=row["artifacts"]["submitted"],
    )
    if (ep / "candidate-lock.json").exists():
        lock = read(ep / "closure/terminal-code/lock.json")
        row["final_source"] = lock.get("source_reference")
        row["final_version_tests"] = [
            e["at"] for e in checks if e.get("source") and e["source"] == row["final_source"]
        ]
    selections = defaultdict(set)
    paths = defaultdict(set)
    for event in trace:
        if "passed" in event:
            selections[event["who"]].add(old.identity(event["selection"]))
        if event.get("path"):
            paths[event["who"]].add(event["path"])
    row["staff_comparison"] = dict(
        peer_only_selections=len(selections["member_002"] - selections[ctx.SIGNER]),
        shared_selections=len(selections["member_002"] & selections[ctx.SIGNER]),
        overlapping_edits=sorted(paths["member_002"] & paths[ctx.SIGNER]),
        peer_messages_with_later_owner_work=[
            x["step"]
            for x in row["claims"]
            if x["recipient"] == ctx.SIGNER and x["presented"] and x["later_actions_to_review"]
        ],
    )
    row["review"] = dict(
        independent_new_finding=None,
        complementary_perspective=None,
        adoption=None,
        repair_impact=None,
        reason="Human review required. Timing and counts alone do not establish attribution.",
    )


def audit(final=False):
    ledger = sqlite3.connect(CASH.as_uri() + "?mode=ro", uri=True)
    ledger.row_factory = sqlite3.Row
    bills = defaultdict(list)
    for b in ledger.execute("SELECT * FROM calls WHERE arm LIKE ?", (V + "-%",)):
        bills[b["task"], b["arm"][len(V) + 1 :]].append(b)
    ledger.close()
    result = dict(
        physical=usage([b for block in bills.values() for b in block]),
        groups={},
        errors=[],
        rows=[],
    )
    # Attribute all recovery charges separately. Never replace failed attempts
    # or include a prescribed action in the four-arm factorial comparison.
    controls = dict(CONTROLS)
    for kind, task in CONTROLS.items():
        for folder in sorted(GEN.glob(kind + "-r[0-9]*")):
            if (folder / task / "started.json").exists():
                controls[folder.name] = task
    for a in [base.PREFIX, *ARMS, *controls]:
        data = []
        for i in TASKS:
            if a in controls and controls[a] != i:
                continue
            folder = GEN / a / i
            branch = read(folder / "generation-status.json")
            manifest = read(GEN / base.PREFIX / i / "episode/boundary-v314.json")
            paid = usage(bills[i, a])
            row = dict(
                task=i,
                arm=a,
                status=branch.get(
                    "status", "running" if (folder / "started.json").exists() else "queued"
                ),
                termination=branch.get("termination"),
                error=branch.get("error"),
                provider=paid,
                source=str(folder.relative_to(old.ROOT)),
                manifest=manifest.get("checkpoint"),
                logical_tokens=paid.get("tokens", 0)
                + (manifest.get("tokens", 0) if a != base.PREFIX else 0),
            )
            if final and branch:
                try:
                    inspect(row, folder)
                except Exception as exc:
                    result["errors"].append([i, a, repr(exc)[:240]])
            data.append(row)
        done = [x for x in data if x["status"] == "closed" and x.get("profile") is not None]
        group = dict(
            status=Counter(x["status"] for x in data),
            paid_yuan=sum(x["provider"].get("nanoyuan", 0) for x in data) / 1e9,
            tokens=sum(x["provider"].get("tokens", 0) for x in data),
            requests=sum(x["provider"].get("calls", 0) for x in data),
        )
        if done:
            group.update(
                audited=len(done),
                mean_logical_tokens=sum(x["logical_tokens"] for x in done) / len(done),
                teams_with_peer_test=sum(bool(x["peer_tests"]) for x in done),
                teams_with_integrated_peer_patch=sum(x["profile"]["integrated"] for x in done),
                teams_with_signed_peer_patch=sum(x["profile"]["signed_peer_product"] for x in done),
                submitted=sum(x["profile"]["submitted"] for x in done),
                messages=sum(len(x["claims"]) for x in done),
                presented=sum(x["profile"]["delivered"] for x in done),
                tested_final_version=sum(bool(x.get("final_version_tests")) for x in done),
            )
        result["groups"][a] = group
        result["rows"].extend(data)
    if final:
        if any(r["status"] in ("running", "queued") for r in result["rows"]) or result[
            "physical"
        ].get("pending"):
            raise RuntimeError("queue active or incomplete")
        by = {(r["task"], r["arm"]): r for r in result["rows"]}
        paired = {}
        for i in TASKS:
            g = [by[i, a] for a in ARMS]
            if not all(
                r.get("status") == "closed" and r.get("profile") and not r.get("flags") for r in g
            ):
                continue
            assert len({r["restored"] for r in g}) == 1
            paired[i] = {}
            for metric, fn in {
                "logical_tokens": lambda r: r["logical_tokens"],
                "submitted": lambda r: r["profile"]["submitted"],
                "signed_peer_product": lambda r: r["profile"]["signed_peer_product"],
                "peer_only_selection": lambda r: bool(
                    r["staff_comparison"]["peer_only_selections"]
                ),
                "final_test": lambda r: bool(r.get("final_version_tests")),
                "repeat_checks": lambda r: r["exact_repeats"],
            }.items():
                a, b, c, d = map(fn, g)
                paired[i][metric] = dict(
                    prompt=((b - a) + (d - c)) / 2,
                    view=((c - a) + (d - b)) / 2,
                    interaction=d - b - c + a,
                    joint=d - a,
                )
        result["paired_complete_tasks"] = paired
        result["effects"] = (
            {
                k: {
                    f: sum(t[k][f] for t in paired.values()) / len(paired)
                    for f in next(iter(paired.values()))[k]
                }
                for k in next(iter(paired.values()))
            }
            if paired
            else {}
        )
        result["logical_costs"] = {
            a: result["groups"][a]["paid_yuan"] + result["groups"][base.PREFIX]["paid_yuan"]
            for a in ARMS
        }
        old.save(DEST / "audit.json", result)
    print(
        json.dumps({k: v for k, v in result.items() if k != "rows"}, ensure_ascii=False, indent=1)
    )


if __name__ == "__main__":
    audit(sys.argv[1:] == ["final"])
