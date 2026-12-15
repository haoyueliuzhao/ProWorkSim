"""Read-only, teacher-forced checks. No simulation of new model decisions."""

from pathlib import Path
import hashlib
from types import SimpleNamespace
from proworksim.software_benchmark_world_v054 import SoftwareCollaborationWorld
import json
import sys
from collections import Counter

sys.path.insert(0, str(Path(__file__).resolve().parent))
from audit_local_v321 import OUT, read, RUN, parse_call
from proworksim.software_team_v322 import test_hint
from proworksim.software_team_v322 import stale_trigger, compare_counts, published_tools, library


def check_source(ep, wire, event):
    # Only read the immutable versions referenced at the decision. No runtime restoration.
    member = event["actor"]
    card = json.loads(wire["messages"][-1]["content"])
    ref = card["task_context"]["validation_scope"]["object_version"]
    folder = ep / "prepared/world/control"
    arts = read(folder / "state.json")["artifacts"]
    a = arts[ref["object_id"]]
    assert a["owner"] == member
    (base,) = [v for v in arts.values() if v["filename"] == "baseline.json"]

    def version(art, num):
        p = folder / "versions" / art["artifact_id"] / num / art["filename"]
        assert hashlib.sha256(p.read_bytes()).hexdigest() == art["versions"][num]["sha256"]
        return art, num, read(p)

    initial = version(base, "v1")
    current = version(a, ref["version_id"])
    assignments = {
        m["package"]["id"]: m["package"]["owner"]
        for m in card["organization_context"]["assignments"]
    }
    ids = event["task_ids"]
    if any(assignments.get(k) != member for k in ids):
        assert event.get("error") == "dynamic_owner_required"
        return "owner_conflict"
    if ids:
        assert event["ok"]
        return "existing_authorized_receipt"
    # Replay the immutable publishing primitive without mutating, sharing or closing the old world.
    work = {"patches": {}}
    world = SimpleNamespace(
        _software=lambda: work,
        _bundle=lambda actor, baseline=False: initial if baseline else current,
        _share_fixed=lambda *a: None,
        _event=lambda *a, **kw: None,
    )
    try:
        SoftwareCollaborationWorld._action_fix_patch(world, member, "SOFTWARE27", [], "offline")
    except ValueError as exc:
        if str(exc) != "No changed entry to publish":
            raise
        return "unchanged_source"
    patch = work["patches"]["patch-1"]
    assert (
        patch["source_reference"] == ref
        and patch["author"] == member
        and patch["base_reference"]["version_id"] == "v1"
        and not patch["task_snapshots"]
    )
    return "unbound_source_valid"


def audit():
    rows = [
        json.loads(line)
        for line in (OUT / "audit-96.jsonl").read_text().splitlines()
        if line.strip()
    ]
    panel = {r["instance_id"]: r for r in read(OUT / "protocol.json")["rows"]}
    tally = Counter()
    evidence = []
    for r in rows:
        if "events" not in r:
            continue
        d = RUN / "generation/osa-local-v321" / r["group"] / r["task"]
        ep = d / "episode"
        fits = {
            j["step"]: j["opportunity"]
            for j in map(json.loads, (ep / "fit.jsonl").read_text().splitlines())
            if j["opportunity"]
        }
        gates = {
            j["step"]: j for j in map(json.loads, (ep / "gate.jsonl").read_text().splitlines())
        }
        calls = [c for c in read(d / "local-calls.json") if c["role"] == "worker"]
        events = {e["step"]: e for e in r["events"]}
        cfg = read(Path(panel[r["task"]]["configuration"]["path"]))
        live = read(ep / "prepared" / "role-public-test-selection.json")["entry"]
        assert live["argv"] == cfg["public_test_entry"]["argv"] and live["instance_id"] == r["task"]
        front = library.frontend(cfg["public_test_entry"])
        name = r["group"] + "/" + r["task"]
        last = None
        for step, c in fits.items():
            gate = gates[step]
            block = stale_trigger(
                last,
                c,
                observation=gate["observation"],
                event=gate["event"],
                action=gate["action"],
                error=events.get(step, {}).get("error"),
            )
            last = c
            swaps = [
                t
                for a in r["changes"]
                if a["step"] == step
                for t in a.get("transfers", [])
                if t["key"] == "owner"
            ]
            for t in swaps:
                tally["owner_transfers"] += 1
                if t["back_after"]:
                    tally["reversals"] += 1
                    tally["flagged_reversals"] += int(block)
                    evidence.append([name, step, "transfer_back", block])
        track = {}
        for c in r["changes"]:
            for t in c.get("transfers", []):
                if t["key"] == "owner":
                    tally["subsequent_transfers"] += int(t["task"] in track)
                    track[t["task"]] = t["new"]
        example_cache = {}
        for call, e in zip(calls, r["events"], strict=True):
            if e["tool"] == "fix_patch":
                q = read(ep / "api" / call["request"] / "http_request.raw")
                desc = next(
                    t["function"]
                    for t in published_tools(q["tools"], True)
                    if t["function"]["name"] == "fix_patch"
                )
                assert (
                    "unbound" in desc["description"]
                    and desc["parameters"]["properties"]["task_ids"]["minItems"] == 0
                )
                k = (
                    "unbound_contract"
                    if e["task_ids"] == []
                    else "bound_success"
                    if e["ok"]
                    else "ownership_denied"
                )
                tally[k] += 1
                status = check_source(ep, q, e)
                tally[status] += 1
                evidence.append([name, e["step"], k, e["task_ids"], status])
            if e.get("error") == "public_test_selection_invalid":
                tally["rejected_" + front] += 1
                folder = ep / "api" / call["request"]
                wire = read(folder / "http_request.raw")
                card = json.loads(wire["messages"][-1]["content"])
                ref = card["task_context"]["validation_scope"]["object_version"]
                actor = e["actor"]
                assert card["organization_context"]["member"] == actor
                root = ep / "prepared/world/control/versions" / ref["object_id"] / ref["version_id"]
                k = (actor, ref["version_id"])
                if k not in example_cache:
                    bundle = read(root / (actor + ".json"))
                    fake = SimpleNamespace(
                        _bundle=lambda a: (None, None, bundle),
                        public_test_entry=live,
                    )
                    hint = test_hint(fake, actor)
                    example_cache[k] = hint.get(
                        "format_example_only", {"selection": {"kind": "full"}}
                    )["selection"]
                example = example_cache[k]
                assert example["kind"] in ("full", front)
                args = parse_call(read(folder / "http_response.raw"))[1]
                tally["rejected_wrong_frontend"] += int(
                    (args.get("selection") or {}).get("kind") not in (None, front, "full")
                )
                tally["focused_example_validated"] += int(example["kind"] == front)
                evidence.append([name, e["step"], "selection_rejected", front, example])
        for rec in r["missing_test_counts"]:
            j = read(ep / "public-test-rpc" / rec["folder"] / "response.json")
            n = compare_counts(j["groups"]["public_repository_tests"]["output"])
            assert n == rec["stdout_count"] and j["counts"]["tests_run"] is None
            tally["diagnostic_count" if n is not None else "unknown_count"] += 1
            evidence.append([name, rec["step"], "stdout_only", n])
        if name == "Q-Q/pytest-dev__pytest-6202":
            assert [e["tool"] for e in r["events"] if e["step"] in (49, 50, 56, 63)] == [
                "fix_patch",
                "integrate_patch",
                "handoff_patch",
                "submit_integration",
            ]
            assert r["delivery"]
    assert (tally["unbound_contract"], tally["bound_success"], tally["ownership_denied"]) == (
        15,
        4,
        2,
    )
    assert (
        tally["reversals"] == 72
        and sum(
            n
            for k, n in tally.items()
            if k in ("rejected_django", "rejected_pytest", "rejected_sympy")
        )
        == 137
    )
    return dict(
        scope="Historical inputs only. Gate comparison holds old trajectory fixed. No old grade changes or synthetic continuations.",
        counts=tally,
        events=evidence,
    )


if __name__ == "__main__":
    x = audit()
    print(x["counts"])
    (OUT.with_name("local-v322") / "replay.json").write_text(json.dumps(x, indent=2) + "\n")
