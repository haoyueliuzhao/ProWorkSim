"""Combine closed panels, inspect submitted source and extract observed instructions. No dispatch."""

from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from audit_local_v321 import A, ROOT, RUN, read, workers
from evidence_local_v323 import duties

OUT = ROOT / "artifacts/local-v324/review"
ROUTES = {
    "osa": "episode/osa-api",
    "worker": "episode/api",
    "condenser": "episode/api",
    "opening": "requests",
}


def prompts(base, calls, arm, inventory, examples):
    for call in calls:
        role = call["role"]
        file = base / ROUTES[role] / call["request"] / "http_request.raw"
        wire = read(file)
        msg = wire["messages"][0]
        name = role
        text = msg["content"]
        if role == "condenser":
            assert msg["role"] == "user" and "<EVENT>" in text
            text = text.split("<EVENT>", 1)[0]
        else:
            assert msg["role"] == "system"
        if role == "worker":
            name = "solo" if arm == "S" else "team"
            ctx = json.loads(wire["messages"][-1]["content"])
            key = arm + "/" + call["member"]
            if "pytest-8399" in base.name and key not in examples:
                examples[key] = dict(
                    current=ctx["organization_context"]["assignments"],
                    next_choice=ctx["decision_context"].get("next_choice"),
                    tool_boundary=ctx["decision_context"].get("tool_boundary"),
                )
            if arm == "D" and "pytest-8399" in base.name:
                for tool in wire["tools"]:
                    fn = tool["function"]
                    if fn["name"] in {
                        "fix_patch",
                        "handoff_patch",
                        "integrate_patch",
                        "complete_work",
                        "complete_evidence",
                        "submit_integration",
                    }:
                        examples.setdefault("tools", {}).setdefault(fn["name"], fn["description"])
        row = inventory.setdefault(
            name, dict(text=text, sha256=sha256(text.encode()).hexdigest(), calls=0)
        )
        assert row["text"] == text
        row["calls"] += 1


def content(ep, ref, names):
    folder = ep / "prepared/world/control/versions" / ref["object_id"] / ref["version_id"]
    (file,) = folder.glob("*.json")
    files = read(file)["files"]
    return {k: files.get(k) for k in names}


def publications(ep, steps, final):
    """Check actual file values. A later rewrite is deliberately left unattributed."""
    ledger = read(ep / "boundary.json")["outcomes"]
    records = []
    for e in steps:
        if e["tool"] != "fix_patch" or not e["ok"] or e["actor"] == A:
            continue
        pub = ledger[e["step"] - 1]["response"]["result"]
        events = [
            x
            for x in steps
            if x.get("patch_id") == pub["patch_id"] and x["ok"] and x.get("accepted")
        ]
        merge = next(
            (x for x in events if x["actor"] == A and x["tool"] == "integrate_patch"), None
        )
        paths = pub["changed_paths"]
        assert pub["changed_path_count"] == len(paths)
        original = content(ep, pub["base_reference"], paths)
        authored = content(ep, pub["source_reference"], paths)
        submitted = content(ep, final, paths)
        effect = {}
        if merge:
            m = ledger[merge["step"] - 1]["response"]["result"]
            after = content(ep, m["source_reference"], paths)
            for k in paths:
                effect[k] = dict(
                    changed_from_baseline=original[k] != authored[k],
                    same_on_merge=after[k] == authored[k],
                    same_at_submission=submitted[k] == authored[k],
                    reverted=submitted[k] == original[k],
                )
        records.append(
            dict(
                author=e["actor"],
                patch=pub["patch_id"],
                publication=e["step"],
                handoff=[x["step"] for x in events if x["tool"] == "handoff_patch"],
                signer_merge=merge and merge["step"],
                paths=effect,
            )
        )
    return records


def dynamic(ep, steps):
    actual = read(ep / "result.json")["decisions"]
    windows = duties(ep, steps)
    # The earlier tracker included an unrelated ROLE when D6 specified a patch.
    for w in windows:
        match = next(d for d in actual if d.get("key") == w["instance"])
        integrate = next(
            (
                o
                for o in match["completed"]
                if o["operation"] == "INTEGRATE"
                and o["member"] == w["actor"]
                and o["task"] == w["package"]
            ),
            None,
        )
        if integrate:
            from evidence_local_v323 import roles

            w["responsibilities"] = [integrate["role"]]
            w["end"] = max(e["step"] for e in steps)
            w["reason"] = "end"
            for later in actual:
                if later["opportunity"] <= w["start"] or later["status"] != "CHANGE":
                    continue
                graph = read(ep / "graph-objects" / (later["after"] + ".json"))["data"]
                if integrate["role"] not in roles(graph, w["package"], w["actor"]):
                    w["end"] = later["opportunity"]
                    w["reason"] = "role_replaced_or_closed"
                    break
            w["opportunities"] = sum(
                w["start"] < e["step"] <= w["end"] and e["actor"] == w["actor"] for e in steps
            )
    records = []
    for d in actual:
        idx = d["opportunity"]
        path = ep / "decisions" / f"{idx:04d}"
        state = read(path / "state.json")
        trace = read(path / "assessment.json")
        choices = trace[0]["menu"]["available"]
        offered = {
            o["dimension"] for key in choices for o in state["candidates"][key]["operations"]
        }
        ops = d.get("completed", [])
        turn = next((o["member"] for o in ops if o["operation"] == "TURN"), None)
        nxt = next((e for e in steps if e["step"] > idx), None)
        if d["status"] == "CHANGE":
            before, after = [
                read(ep / "graph-objects" / (d[k] + ".json"))["data"] for k in ["base", "after"]
            ]
            assert any(before[k] != after[k] for k in before if k != "version")
            assert nxt and nxt["graph"] == after["version"] == d["version_after"]
        records.append(
            dict(
                step=idx,
                status=d["status"],
                logged_source=d.get("disposition_source"),
                first_phase=trace[0]["phase"],
                tokens=d.get("tokens"),
                access_members=list(state["execution_access"]),
                choices=len(choices),
                api_calls=sum(x["phase"] in ("organization", "organization_repair") for x in trace),
                menu_removals=Counter(trace[0]["menu"]["removed"].values()),
                menu_dimensions=sorted(offered),
                active_dimensions=sorted({o["dimension"] for o in ops}),
                turn=turn,
                next_member=nxt and nxt["actor"],
                deferred=len(trace[0].get("deferred_for_handoff", [])),
                errors=[x["error"] for x in trace if x.get("error")],
            )
        )
    return dict(
        decisions=records,
        windows=windows,
        bound_products=sum(len(x["native_products"]) for x in read(ep / "assignment-ledger.json")),
    )


def review(v):
    g = RUN / f"generation/osa-local-v{v}"
    summary = read(g / "summary.json")
    inventory, examples, rows, detail = {}, {}, [], {}
    for f in sorted(g.glob("openings/Q/*/local-calls.json")):
        prompts(f.parent, read(f), None, inventory, examples)
    for r in summary["rows"]:
        b = g / r["group"] / r["task"]
        arm = r["group"][-1]
        ep = b / "episode"
        ends = read(b / "endpoints.json")
        code = ends["code"]
        assert code["tree"] == ends["delivery"]["tree"]
        opening = read(b / "opening.json")
        calls = read(b / "local-calls.json")
        prompts(b, calls, arm, inventory, examples)
        steps = workers(b, code["source_reference"])
        tests = [e for e in steps if e["tool"] == "run_tests"]
        key = arm + "/" + r["task"]
        evidence = dict(publications=publications(ep, steps, code["source_reference"]))
        if arm == "D":
            assert opening == read(g / "Q-I" / r["task"] / "opening.json")
            evidence.update(dynamic(ep, steps))
            evidence["opening_graph_sha256"] = sha256(
                json.dumps(opening["graph"], sort_keys=True).encode()
            ).hexdigest()
            assert sum(x["api_calls"] for x in evidence["decisions"]) == sum(
                c["role"] == "osa" for c in calls
            )
        detail[key] = evidence
        usage = Counter()
        for c in calls:
            usage[c["member"] if c["role"] == "worker" else c["role"]] += c["total_tokens"]
        assert sum(usage.values()) + opening["tokens"] == r["usage"]["tokens"]
        rows.append(
            dict(
                version=v,
                task=r["task"],
                arm=arm,
                initial_members=len(opening["graph"]["members"]) if opening["graph"] else 1,
                opening=opening["status"],
                code=r["code"],
                delivery=r["delivery"],
                empty=code["empty"],
                grading=code["status"],
                logical_tokens=r["usage"]["tokens"],
                input_tokens=r["usage"]["input_tokens"],
                output_tokens=r["usage"]["output_tokens"],
                opening_tokens=opening["tokens"],
                osa_tokens=usage["osa"],
                summary_tokens=usage["condenser"],
                **{m: usage[m] for m in ("member_001", "member_002", "member_003")},
                worker_calls=len(steps),
                changes=len(r["changes"]),
                tests=len(tests),
                test_executions=sum(t["executed"] for t in tests),
                peer_publications=len(evidence["publications"]),
                signer_merges=sum(bool(x["signer_merge"]) for x in evidence["publications"]),
                wall_seconds=round(
                    read(b / "generation-status.json")["finished"]
                    - read(b / "started.json")["time"],
                    2,
                ),
            )
        )
    assert sum(x["calls"] for x in inventory.values()) == summary["physical"]["calls"]
    return dict(
        physical=summary["physical"], prompts=inventory, examples=examples, detail=detail
    ), rows


def main():
    OUT.mkdir(exist_ok=True)
    both = {}
    table = []
    for v in [323, 324]:
        both[str(v)], rows = review(v)
        table.extend(rows)
    for key, item in both["324"]["detail"].items():
        if key.startswith("D/"):
            assert (
                item["opening_graph_sha256"] == both["323"]["detail"][key]["opening_graph_sha256"]
            )
    (OUT / "evidence.json").write_text(json.dumps(both, ensure_ascii=False, indent=2) + "\n")
    with (OUT / "teams.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(table[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(table)


if __name__ == "__main__":
    main()
