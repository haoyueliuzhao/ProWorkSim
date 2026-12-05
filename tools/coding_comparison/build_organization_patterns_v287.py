"""Version original episodes, index witnessed ordered transitions and replay the frozen native menu."""

from collections import Counter, defaultdict
from pathlib import Path
import json, sys, re

sys.path.insert(0, str(Path(__file__).resolve().parent))
import organization_learning_v280 as eng
from collect_pattern_sites_v288 import OUT
from organization_learning_v280 import ROOT, identity, read, save, rel, digest
from proworksim import software_organization_pattern_index as idx


def corpus():
    archived = read(eng.OLD / "history/archives.json")
    outcomes = {v["episode"]: v for v in archived.values()}
    lib = eng.memory.load(eng.LIBRARY, read(eng.ART / "library.json")["revision"])
    prior = {
        o["source"]["source"]: o
        for r in lib.values()
        if r["kind"] != "Counterexample"
        for o in r["observations"]
    }
    records = {}
    skip = Counter()

    def add(
        task, f, source, ops, stage, before, after, state, expected, producer, recipient, versions
    ):
        ref = rel(f)
        source_ref = rel(source)
        o = prior.get(ref, {})
        if o and digest(f) != o["source"]["sha256"]:
            raise ValueError("Changed historical outcome")
        ep = f.parent if stage == "opening" else f.parents[2]
        archived_result = outcomes.get(rel(ep), {})
        old = o.get("observed_outcome", {})
        actual = {
            k: old.get(k)
            for k in ("formed", "delivered", "adopted", "verified", "correct_delivery")
        }
        if actual["correct_delivery"] is None:
            actual["correct_delivery"] = archived_result.get("outcome", {}).get("delivery")
        raw = digest(f)
        st = digest(source)
        eid = identity([task, stage, raw, st])[:20]
        records.setdefault(
            eid,
            dict(
                id=eid,
                level="L1",
                stage=stage,
                task=task,
                repo=eng.campaign.repo(task),
                batch=ep.relative_to(eng.RUN / "generation").parts[0],
                state=state,
                family=idx.family(ops),
                operations=ops,
                dimensions=idx.vector(ops),
                versions=versions,
                before_graph=before,
                after_graph=after,
                proposal_source=ref,
                sha256=raw,
                state_source=source_ref,
                state_sha256=st,
                observation_source=rel(
                    eng.ART / "experience" / (read(eng.ART / "library.json")["revision"] + ".json")
                )
                if o
                else None,
                expected=dict(
                    producer=producer or o.get("producer"),
                    receiver=recipient or o.get("recipient"),
                    artifact=expected or o.get("expected_product"),
                ),
                actual=actual,
                causal_effect="unknown",
                matched_counterfactual=None,
                episode_outcome_source=archived_result.get("outcome_source"),
                observed_alternatives=o.get("available_counterfactual_choices", []),
            ),
        )

    for f in sorted((eng.RUN / "generation").glob("osa-*/*/*/episode/decisions/*/decision.json")):
        task = next(
            (x for x in reversed(f.parts) if re.fullmatch(r"[\w.-]+__[\w.-]+-\d+", x)), None
        )
        if not task:
            continue
        d = read(f)
        source = f.with_name("state.json")
        if d.get("status") not in ("CHANGE", "KEEP") or not source.exists():
            continue
        s = read(source)
        ops = d["completed"]
        status = d["status"]
        key = d.get("base")
        if (
            not key
            or key != s.get("base_hash")
            or not d.get("after")
            or d["version_after"] != d["version_before"] + len(ops)
        ):
            skip["unbound_version"] += 1
            continue
        if (status == "KEEP") != (len(ops) == 0):
            skip["inconsistent_keep"] += 1
            continue
        matches = [k for k, c in s["candidates"].items() if c["operations"] == ops]
        if ops and not matches:
            skip["menu_mismatch"] += 1
            continue
        b = idx.bind(s, matches[0] if ops else "KEEP")
        assert b["base"] == d["version_before"]
        cand = s["candidates"][matches[0]] if matches else {}
        add(
            task,
            f,
            source,
            ops,
            "response",
            key,
            d["after"],
            idx.projection(s),
            cand.get("artifact"),
            cand.get("producer"),
            cand.get("consumer"),
            [d["version_before"], d["version_after"]],
        )
    for ref, o in prior.items():
        if not ref.endswith("/opening.json"):
            continue
        f = ROOT / ref
        source = ROOT / o["source"]["state"]
        if not f.exists() or not source.exists():
            skip["opening_unavailable"] += 1
            continue
        d = read(f)
        ops = d["operations"]
        if d["after"]["version"] != d["before"]["version"] + len(ops):
            skip["opening_version"] += 1
            continue
        ctx = o["context"]
        s = dict(
            tags=sorted(ctx["project"] + ctx["work"]),
            dimensions=[],
            mismatches=[],
            project=o["source"]["state_sha256"],
            work=identity(ctx["work"]),
            organization=identity(d["before"]),
            resources=ctx["resources"],
            live=len(d["before"]["members"]),
        )
        add(
            o["source"]["task"],
            f,
            source,
            ops,
            "opening",
            identity(d["before"]),
            identity(d["after"]),
            s,
            None,
            None,
            None,
            [d["before"]["version"], d["after"]["version"]],
        )
    return records, skip


def run():
    dest = OUT / "v287"
    allcases, skips = corpus()
    selected = {}
    counts = Counter()
    tasks = Counter()
    repos = Counter()

    def take(e):
        if e["id"] in selected:
            return
        selected[e["id"]] = e
        counts[e["stage"], idx.ordered_shape(e["operations"]), tuple(e["state"]["tags"])] += 1
        tasks[e["task"]] += 1
        repos[e["repo"]] += 1

    def key(e):
        return (
            counts[e["stage"], idx.ordered_shape(e["operations"]), tuple(e["state"]["tags"])],
            repos[e["repo"]],
            tasks[e["task"]],
            e["id"],
        )

    # Preserve all witnessed native operation types, stage diversity and observed failures of production.
    for k in sorted({o["operation"] for e in allcases.values() for o in e["operations"]}):
        candidates = [
            e for e in allcases.values() if any(o["operation"] == k for o in e["operations"])
        ]
        take(min(candidates, key=key))
    for pred, minimum in [
        (lambda e: e["stage"] == "opening", 12),
        (lambda e: e["actual"]["formed"] is False or e["actual"]["verified"] is False, 20),
        (lambda e: not e["operations"] and e["stage"] == "response", 12),
        (lambda e: True, 80),
    ]:
        while sum(pred(e) for e in selected.values()) < minimum:
            pool = [e for e in allcases.values() if pred(e) and e["id"] not in selected]
            if not pool:
                break
            take(min(pool, key=key))
    patterns, edges = idx.patterns(list(selected.values()))
    # Instance evidence remains single-counted under each indexed dimension and outcome lookup.
    postings = defaultdict(lambda: defaultdict(list))
    for e in selected.values():
        for t in e["state"]["tags"]:
            postings["state"][t].append(e["id"])
        for m in e["state"]["mismatches"]:
            postings["problem"][m["problem"]].append(e["id"])
        for d, v in e["dimensions"].items():
            if v["changed"]:
                postings["transform"][d].append(e["id"])
        if not e["operations"]:
            postings["transform"]["KEEP"].append(e["id"])
        for f, v in e["actual"].items():
            postings["outcome"][f + "=" + str(v)].append(e["id"])
    postings = {
        axis: {k: sorted(set(ids)) for k, ids in vals.items()} for axis, vals in postings.items()
    }
    graph = dict(
        episodes=selected, patterns=patterns, strategy_rules={}, relations=edges, postings=postings
    )
    h = identity(graph)
    save(dest / "objects" / (h + ".json"), graph)
    check = []
    for e in selected.values():
        ops = e["operations"]
        assert sorted(i for d in e["dimensions"].values() for i in d["positions"]) == list(
            range(len(ops))
        )
        assert (
            digest(ROOT / e["proposal_source"]) == e["sha256"]
            and digest(ROOT / e["state_source"]) == e["state_sha256"]
        )
        if e["stage"] == "opening":
            continue
        s = read(ROOT / e["state_source"])
        choice = next((k for k, c in s["candidates"].items() if c["operations"] == ops), "KEEP")
        if idx.bind(s, choice)["operations"] != ops:
            raise ValueError("Lost historical binding")
        check.append(e["id"])
    examples = {k: len(v) for k, v in postings["transform"].items()}
    result = dict(
        revision=h,
        objects=rel(dest / "objects" / (h + ".json")),
        admitted=len(selected) == 80 and set(idx.DIMS) <= set(examples),
        raw_eligible=len(allcases),
        omitted=skips,
        episodes=len(selected),
        stages=Counter(e["stage"] for e in selected.values()),
        repos=len(repos),
        tasks=len(tasks),
        patterns=len(patterns),
        multi_task_patterns=sum(
            p["maturity"] == "multi_task_hypothesis" for p in patterns.values()
        ),
        native_order_replays=len(check),
        dimension_lookup=examples,
        counterexample_instances=sum(
            e["actual"]["formed"] is False or e["actual"]["verified"] is False
            for e in selected.values()
        ),
        validated_strategies=0,
        exposure="Historical selection intentionally stratified on observed negative evidence for engineering. Never use these counts as treatment effects. Negative findings disprove unconditional production, not causal value.",
        relation_counts=Counter(x[1] for x in edges),
    )
    save(dest / "registry.json", result)
    if not result["admitted"]:
        raise ValueError(result)


if __name__ == "__main__":
    run()
