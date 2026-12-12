"""v310 observational follow-up. Reconcile v309 without mutating the frozen run.

Use tools/run_offline_scorer_v096.py with this script from the repository.
Inputs are frozen pilot receipts plus local graph snapshots. No model, no Docker.
"""

from collections import Counter
from hashlib import sha256
from pathlib import Path
import json
import mmap
from proworksim.software_organization_fit_v310 import guarded_menu, access_route

ROOT = Path(__file__).resolve().parents[2]
OLD = ROOT / "artifacts/osa-adaptive-v309"
OUT = ROOT / "artifacts/osa-effects-v310"
DYNAMIC = "OSA-Dynamic"


def load(f):
    return json.loads(f.read_bytes())


def check(test, why):
    if not test:
        raise ValueError(why)


def reviewed(rows, revised):
    for row in rows:
        arm = row["arm"]
        if row["task"] == revised["task"]:
            patch = (ROOT / row["source"] / "locked.patch").read_bytes()
            endpoints = load(ROOT / row["source"] / "endpoints.json")
            trial = revised["candidates"][arm]
            check(row["code"] is None and row["delivery"] is None, "not an unknown")
            check(
                all(
                    endpoints[k]["patch"] == trial["patch"] == sha256(patch).hexdigest()
                    for k in ["code", "delivery"]
                ),
                "mismatched candidate",
            )
            check(
                trial["fixture_isolated"] and trial["tests"]["FAIL_TO_PASS"]["success"],
                "missing revised test evidence",
            )
            row["code"] = row["delivery"] = trial["resolved"]
            row["basis"] = revised["revision"]
        else:
            row["basis"] = "original"
        check(all(type(row[k]) is bool for k in ["code", "delivery"]), "unknown remaining")


def diff(a, b):
    # Use unordered edges. Role records include handoffs and coordination jobs;
    # compare each actual attribute separately from the operation that wrote it.
    changed = []
    for k in ["members", "roles", "priority"]:
        if a[k] != b[k]:
            changed.append(k)
    if sorted(a["collaboration"]) != sorted(b["collaboration"]):
        changed.append("collaboration")
    if set(a["work"]) != set(b["work"]):
        changed.append("packages")
    for k in a["work"].keys() & b["work"].keys():
        x, y = a["work"][k], b["work"][k]
        changed.extend(
            f"work.{k}.{attr}" for attr in x.keys() | y.keys() if x.get(attr) != y.get(attr)
        )
    return sorted(changed)


def products(row):
    """Inspect the final event array only, avoiding a >700MB world per branch."""
    src = ROOT / row["source"] / "episode/prepared/world/control/state.json"
    with src.open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as world:
        pos = world.rfind(b'\n  "software_events":')
        check(pos >= 0, "no software events")
        events = json.loads(b"{" + world[pos:])["software_events"]
    patches = {e["patch_id"]: e for e in events if e["kind"] == "patch_fixed"}
    submissions = [e for e in events if e["kind"] == "submit"]
    included = submissions[-1].get("included_patch_ids", []) if submissions else []
    adopted = [
        dict(patch=p, author=patches[p]["author"], paths=patches[p]["changed_paths"])
        for p in included
        if patches[p]["author"] != submissions[-1]["actor_id"]
    ]
    handoffs = [
        dict(id=e["patch_id"], recipient=e["recipient"], actor=e["actor_id"])
        for e in events
        if e["kind"] == "handoff"
    ]
    return dict(
        adopted=adopted,
        handoffs=handoffs,
        edits=Counter(e["actor_id"] for e in events if e["kind"] == "edit"),
        submitted=bool(submissions),
    )


def snapshot_digest(ep, source):
    loc = ep / "prepared/world/control/versions" / source["object_id"] / source["version_id"]
    (doc,) = loc.glob("*.json")
    with doc.open("rb") as f:
        h = sha256()
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
        return h.hexdigest()


def inspect(row):
    ep = ROOT / row["source"] / "episode"
    hist = {
        (e["opportunity"], e["reason"]): e
        for e in map(json.loads, (ep / "graph-history.jsonl").read_text().splitlines())
        if e["reason"] in ("worker", "OSA")
    }
    workers = {n: e["evidence"]["details"] for (n, why), e in hist.items() if why == "worker"}

    def graph(step, kind):
        key = hist[step, kind]["refs"]["organization"]
        return load(ep / "graph-objects" / (key + ".json"))["data"]

    ds = row["decisions"]
    changes = [d["step"] for d in ds if d["applied"]]
    recent = None
    seen = set()
    records = []
    for d in ds:
        t = d["step"]
        loc = ep / "decisions" / f"{t:04}"
        state = load(loc / "state.json")
        g = state["organization_graph"]
        check(g == graph(t, "worker"), "organization snapshot does not match")
        assessments = load(loc / "assessment.json") if (loc / "assessment.json").exists() else []
        offered = assessments[0]["menu"]["available"] if assessments else []
        options = {key: state["candidates"][key]["operations"] for key in offered}
        operations = [o for ops in options.values() for o in ops]
        dims = sorted({o["dimension"] for o in operations})
        remaining, excluded = {}, {}
        if assessments:
            packet, remaining, _, excluded = guarded_menu(state)
            check(set(remaining) | set(excluded) == set(offered), "v309 menu replay drift")
            check(set(remaining).isdisjoint(excluded), "excluded option leaked")
            check(
                all(packet["choices"][k]["operations"] == options[k] for k in remaining),
                "retained operation changed",
            )
        trigger = state["project_graph"]["trigger"]
        pre = trigger["workload"]
        # This is a coarse signal comparison. Other public facts may still differ.
        reduced = bool(
            recent
            and t == recent["step"] + 1
            and pre == recent["assessment_context"]
            and set(d["signals"]) < set(recent["signals"])
        )
        recent = d
        rec = dict(
            step=t,
            decision=d["status"],
            dimensions_offered=dims,
            options=len(options),
            shadow_options=len(remaining),
            shadow_exclusions=excluded,
            owner_writable={
                m: v["writable"] for m, v in state["project_graph"]["owner_next_steps"].items()
            },
            blocked=pre["blocked"],
            release_offered=any(
                o["operation"] in ("REMOVE_DEPENDENCY", "REORDER") for o in operations
            ),
            same_workload_fewer_signals=reduced,
            signals=d["signals"],
        )
        records.append(rec)
        if not d["applied"]:
            continue
        end = next((i for i in changes if i > t), max(workers))
        after = graph(t, "OSA")
        check(
            d["candidate"] in offered
            and after["version"] == d["after"]
            and g["version"] == d["before"],
            "unmatched version or choice",
        )
        actual = diff(g, after)
        turn = next((o["member"] for o in d["operations"] if o["operation"] == "TURN"), None)
        p = d["producer"]
        turns = [i for i in range(t + 1, end + 1) if workers[i]["member"] == p]
        events = [e for e in row["timeline"] if e["at"] in turns]
        rec.update(
            delta=actual,
            proposal=d["dimensions"],
            candidate=d["candidate"],
            expected=d["expected"],
            producer=p,
            recipient=d["consumer"],
            activation=t,
            window_end=end,
            prior_same_choice=d["candidate"] in seen,
            priority=turn,
            next_worker=workers[t + 1]["member"] if t + 1 in workers else None,
            priority_next=(workers[t + 1]["member"] == turn if turn else None),
            first_action=workers[turns[0]]["action"] if turns else None,
            opportunities=turns,
            events=[[e["at"], e["tool"]] for e in events],
            shadow_filter=excluded.get(d["candidate"]),
        )
        seen.add(d["candidate"])
        for op in d["operations"]:
            k = op["operation"]
            if k == "VERIFY":
                obj = state["project_graph"]["structural_facts"]["owner_versions"][op["task"]]
                tests = [
                    e
                    for e in row["timeline"]
                    if e["at"] > t and e["who"] == op["member"] and e["tool"] == "run_tests"
                ]
                signed = state["project_graph"]["candidate_validation"]["source_reference"]
                own = snapshot_digest(ep, obj)
                later = {e["at"]: snapshot_digest(ep, e["source"]) for e in tests}
                rec["check"] = dict(
                    task=op["task"],
                    reviewer=op["member"],
                    route=access_route(state, op),
                    target=obj,
                    contract_source=load(loc / "proposal.json")["product"]["source"],
                    snapshot_sha256=own,
                    reviewer_test_hashes=later,
                    matches_by_content=[n for n, h in later.items() if h == own],
                    signatory_source=signed,
                    alternate_signatory_exact=[e["at"] for e in tests if e["source"] == signed],
                    later_tests=[e["at"] for e in tests],
                    exact=[e["at"] for e in tests if e["source"] == obj],
                )
            if k == "DEPEND":
                rec["dependency"] = dict(
                    task=op["task"],
                    upstream=op["upstream"],
                    new=op["upstream"] not in g["work"][op["task"]]["dependencies"],
                )
            if k == "HANDOFF":
                rec["handoff"] = dict(
                    patch=op["patch"],
                    recipient=op["recipient"],
                    observed=[e["at"] for e in events if e["tool"] == "handoff_patch"],
                )
    return records


def summarize(records):
    changes = [d for d in records if "delta" in d]
    tests = [r["check"] for r in changes if "check" in r]
    return dict(
        decisions=Counter(r["decision"] for r in records),
        menus=sum(bool(r["options"]) for r in records),
        retained_nonempty=sum(bool(r["shadow_options"]) for r in records),
        excluded_options=Counter(x for r in records for x in r["shadow_exclusions"].values()),
        available=Counter(k for r in records for k in r["dimensions_offered"]),
        activated=len(changes),
        affected=Counter(key.split(".")[-1] for d in changes for key in d["delta"]),
        same_choice_again=sum(r["prior_same_choice"] for r in changes),
        only_priority=sum(r["delta"] == ["priority"] for r in changes),
        no_diff=sum(not r["delta"] for r in changes),
        issued_turn=sum(bool(r["priority"]) for r in changes),
        next_turn=sum(r["priority_next"] is True for r in changes),
        got_turn=sum(bool(r["opportunities"]) for r in changes),
        with_timeline_event=sum(bool(r["events"]) for r in changes),
        only_message=sum({e[1] for e in d["events"]} == {"send_message"} for d in changes),
        event_windows=Counter(tool for r in changes for tool in {e[1] for e in r["events"]}),
        same_workload_fewer_signals=sum(r["same_workload_fewer_signals"] for r in records),
        changes_on_reduced_signals=sum(r["same_workload_fewer_signals"] for r in changes),
        verification=dict(
            assigned=len(tests),
            routes=Counter(t["route"] for t in tests),
            later_test=sum(bool(t["later_tests"]) for t in tests),
            matching_snapshot=sum(bool(t["matches_by_content"]) for t in tests),
            signatory_exact=sum(bool(t["alternate_signatory_exact"]) for t in tests),
            on_exact_source=sum(bool(t["exact"]) for t in tests),
        ),
        blocked_no_release=sum(
            bool(r["blocked"]) and not r["release_offered"] and r["options"] > 0 for r in records
        ),
        guard_hits=Counter(d["shadow_filter"] for d in changes if d["shadow_filter"]),
        guard_hits_have_alternative=sum(
            bool(d["shadow_filter"] and d["shadow_options"]) for d in changes
        ),
    )


def main():
    audit = load(OLD / "audit.json")
    revised = load(OLD / "fixture-rescore.json")
    check(
        {m: v["resolved"] for m, v in revised["controls"].items()}
        == {"gold": True, "empty": False},
        "invalid controls",
    )
    rows = audit["rows"]
    reviewed(rows, revised)
    check(len({(r["arm"], r["task"]) for r in rows}) == len(rows) == 18, "panel mismatch")
    for r in rows:
        r["products"] = products(r)
    results = {}
    traces = {}
    for arm, group in audit["by_arm"].items():
        data = [r for r in rows if r["arm"] == arm]
        messages = [e for r in data for e in r["timeline"] if e["tool"] == "send_message"]
        results[arm] = dict(
            code=sum(r["code"] for r in data),
            delivery=sum(r["delivery"] for r in data),
            tokens=group["logical_tokens"],
            cost=group["cost_with_opening"],
            messages=len(messages),
            presented=sum(bool(e["presented"]) for e in messages),
            cached=sum(r["provider"]["cached"] for r in data),
            inputs=sum(r["provider"]["input"] for r in data),
            repeated_selections=sum(r["same_actor_source_selection_repeats"] for r in data),
            delivered_handoffs=sum(len(r["products"]["handoffs"]) for r in data),
            adopted_tasks=sum(bool(r["products"]["adopted"]) for r in data),
            integration_events=sum(
                e["tool"] == "integrate_patch" for r in data for e in r["timeline"]
            ),
            strategy_totals={
                key: sum(r["by_part"].get("OSA", {}).get(key, 0) for r in data)
                for key in ("tokens", "nanoyuan", "calls")
            },
            tasks={
                r["task"]: {
                    k: r[k]
                    for k in (
                        "basis",
                        "code",
                        "delivery",
                        "logical_with_opening",
                        "termination",
                        "calls",
                        "products",
                    )
                }
                for r in data
            },
        )
        if arm == DYNAMIC:
            for r in data:
                records = inspect(r)
                traces[r["task"]] = dict(summary=summarize(records), records=records)
    total = summarize([d for t in traces.values() for d in t["records"]])
    out = dict(
        version="v310-observation",
        source="osa-adaptive-v309",
        batch=audit["batch"],
        results=results,
        total=total,
        traces=traces,
    )
    OUT.mkdir(exist_ok=True)
    (OUT / "effects.json").write_text(json.dumps(out, indent=2, sort_keys=True) + "\n")
    print(total)
    for arm, group in results.items():
        print(arm, {k: v for k, v in group.items() if k != "tasks"})


if __name__ == "__main__":
    main()
