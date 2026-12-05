"""Rebuild the frozen 80-case corpus, then run a label-blind retrieval development replay."""

import json
import mmap
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from organization_learning_v280 import ROOT, digest, read, save, identity
from proworksim import software_organization_dual_index as dual
from proworksim import software_organization_pattern_index as old
import evaluate_pattern_retrieval_v288 as prior_trial
from evaluate_pattern_retrieval_v288 import metrics

BASE = ROOT / "artifacts/osa-pattern-index-v287"
DEST = ROOT / "artifacts/osa-conditional-index-v291"


def axes(g):
    if g is None:
        return {d: None for d in old.DIMS}
    work = g["work"]
    return dict(
        D0=g["members"],
        D1={k: v for k, v in g["roles"].items() if not k.endswith("/INTEGRATE")},
        D2={
            k: {
                f: v[f]
                for f in ("owner", "scope", "children", "file_scope", "related_task")
                if f in v
            }
            for k, v in work.items()
        },
        D3=g["collaboration"],
        D4={k: v["dependencies"] for k, v in work.items()},
        D5={k: v["reviewer"] for k, v in work.items()},
        D6={k: v for k, v in g["roles"].items() if k.endswith("/INTEGRATE")},
        D7=g["priority"],
    )


def journal(path):
    """Read only a decision journal from a large immutable world snapshot; verify its entries downstream."""
    if not path.is_file() or path.stat().st_size == 0:
        return {}
    found = {}
    with path.open("rb") as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
        cursor = 0
        marker = re.compile(rb'"patch_journal"\s*:\s*(?=\{)')
        while True:
            start = data.find(b'"patch_journal"', cursor)
            if start < 0:
                break
            cursor = start + 15
            if start and data[start - 1] == 92:
                continue
            match = marker.match(data, start)
            if not match:
                continue
            start = match.end()
            size = 65536
            while True:
                end = min(start + size, len(data))
                try:
                    value, _ = json.JSONDecoder().raw_decode(
                        data[start:end].decode("utf-8", errors="ignore")
                    )
                    break
                except json.JSONDecodeError:
                    if end == len(data):
                        raise
                    size *= 2
            for key, entry in value.items():
                if isinstance(entry, dict) and entry.get("receipt") and entry.get("observed"):
                    found[key] = entry
    return found


def cases():
    old_root = BASE / "v287"
    reg = read(old_root / "registry.json")
    bank = read(ROOT / reg["objects"])
    assert identity(bank) == reg["revision"]
    lineage = read(old_root / "execution-lineage.json")
    records = []
    evidence = {}
    # Only materialize a post-state when its complete canonical hash matches the logged result.
    known = {}
    for e in bank["episodes"].values():
        if e["stage"] == "response":
            for f in (ROOT / e["proposal_source"]).parents[1].glob("*/state.json"):
                if f not in known:
                    known[f] = read(f)["organization_graph"]
    snapshots = {identity(g): g for g in known.values()}
    journals = {}
    for key, e in sorted(bank["episodes"].items()):
        sources = [(e["state_source"], e["state_sha256"]), (e["proposal_source"], e["sha256"])]
        for f, h in sources:
            if digest(ROOT / f) != h:
                raise ValueError(f)
        state, decision = [read(ROOT / f) for f, _ in sources]
        entry = {}
        journal_source = None
        if e["stage"] == "opening":
            before, after = decision["before"], decision["after"]
            ops = decision["operations"]
            sig = dict(
                stage="opening",
                project=sorted(e["state"]["tags"]),
                organization=[],
                relations=[],
                resources=e["state"]["resources"],
                source_graphs=e["state_sha256"],
            )
        else:
            before = state["organization_graph"]
            f = (ROOT / e["proposal_source"]).parents[2] / "prepared/world/control/state.json"
            if f not in journals:
                journals[f] = journal(f)
            entry = journals[f].get(state["decision_key"], {})
            if entry:
                receipt = entry["receipt"]
                if (
                    receipt.get("key"),
                    receipt.get("base"),
                    receipt.get("after"),
                    receipt.get("completed"),
                    identity(entry["source"]),
                    identity(entry["observed"]),
                ) != (
                    decision["key"],
                    e["before_graph"],
                    e["after_graph"],
                    decision["completed"],
                    e["before_graph"],
                    e["after_graph"],
                ):
                    raise ValueError("Journal provenance mismatch")
                journal_source = dict(
                    path=str(f.relative_to(ROOT)),
                    key=state["decision_key"],
                    entry_sha256=identity(entry),
                )
                snapshots[e["after_graph"]] = entry["observed"]
            after = (
                before if e["before_graph"] == e["after_graph"] else snapshots.get(e["after_graph"])
            )
            ops = decision["completed"]
            sig = dual.signature(state)
            choice = (
                next((k for k, v in state["candidates"].items() if v["operations"] == ops), None)
                if ops
                else "KEEP"
            )
            if old.bind(state, choice)["operations"] != ops:
                raise ValueError("Unbound historical choice")
        assert ops == e["operations"] and identity(before) == e["before_graph"]
        assert after is None or identity(after) == e["after_graph"]
        a, b = axes(before), axes(after)
        dims = {}
        for d, entry in old.vector(ops).items():
            status = (
                "CHANGED"
                if b[d] is not None and b[d] != a[d]
                else "NOT_APPLICABLE"
                if d == "D0" and state.get("condition") == "O-FIXED" and not entry["positions"]
                else "UNCHANGED"
                if b[d] is not None
                else "UNKNOWN"
            )
            dims[d] = dict(
                status=status, before=a[d], after=b[d], applied_positions=entry["positions"]
            )
        scope = e["expected"]
        observed = lineage[key]["observed_work"]
        prior = [
            v
            for v in observed["prior_receiver_actions"]
            if v.get("receipt") and v.get("status") == "ok"
        ]
        target_work = {o["task"] for o in ops if o.get("task") in before["work"]}
        owners = {before["work"][w]["owner"] for w in target_work}
        baseline = entry.get("receiver_before") or {}
        receiver_is_owner = scope["receiver"] is not None and owners == {scope["receiver"]}
        declared = entry.get("expected") or {}
        scope = {
            k: scope.get(k) or declared.get(native)
            for k, native in (
                ("artifact", "artifact"),
                ("producer", "producer"),
                ("receiver", "consumer"),
            )
        }
        # A receiver's observations are not silently attributed to another current owner.
        evidence[key] = dict(
            stage=e["stage"],
            expected=scope,
            recorded=e["actual"],
            evidence_grades={
                k: (
                    "recorded_positive"
                    if v is True
                    else "recorded_negative"
                    if v is False
                    else "unknown"
                )
                for k, v in e["actual"].items()
            },
            producer_actions=observed["producer_actions"],
            predecision_owner_evidence=prior if receiver_is_owner else None,
            recipient_is_owner=receiver_is_owner,
            receiver_at_cut=baseline or None,
            owner_at_cut=baseline
            if receiver_is_owner and baseline.get("member") == scope["receiver"]
            else None,
            journal=journal_source,
            previously_known_content=None,
            incremental_product=None,
            causal_value=None,
            original_boundary=observed["original"],
            boundary_sha256=observed["sha256"],
            source_outcome=e["observation_source"],
            final_result_source=e["episode_outcome_source"],
        )
        composition = dict(
            order=list(range(len(ops))),
            next_steps=[[i, i + 1] for i in range(len(ops) - 1)],
            must_precede=[
                [i, j]
                for i, x in enumerate(ops)
                for j, y in enumerate(ops)
                if i < j
                and x["operation"] == "JOIN"
                and x.get("member") in (y.get("member"), y.get("peer"))
            ],
            proven_parallel=None,
            failure="Reject stale or non-native proposals; re-read current state before any activation.",
            exit_successors=[o["successor"] for o in ops if o["operation"] == "RETIRE"],
        )
        records.append(
            dict(
                id=key,
                task=e["task"],
                repo=e["repo"],
                stage=e["stage"],
                source=sources,
                versions=e["versions"],
                journal=journal_source,
                graph_hashes=[e["before_graph"], e["after_graph"]],
                after_observed=after is not None,
                signature=sig,
                dimensions=dims,
                operations=ops,
                composition=composition,
                family=e["family"],
                expected=scope,
                actual=e["actual"],
                evidence_id=key,
            )
        )
    return records, evidence


def catalog(records):
    p, t, groups = dual.library(records)
    patterns = {}
    edges = []
    for pid, rows in groups.items():
        c = rows[0]
        family = c["family"]
        tasks = sorted({x["task"] for x in rows})
        repos = sorted({x["repo"] for x in rows})
        requires, excludes, expected = old.FAMILIES[family]
        neg = [
            x["id"]
            for x in rows
            if x["actual"]["formed"] is False or x["actual"]["verified"] is False
        ]
        patterns[pid] = dict(
            state=dict(
                stage=c["stage"],
                phase=c["signature"]["stage"],
                problems=c["signature"]["organization"],
            ),
            preconditions=requires,
            ordered_transformation=dual.operations_key(c["operations"]),
            expected_product=c["expected"]["artifact"] or expected,
            product_basis="recorded" if c["expected"]["artifact"] else "family hypothesis",
            observed_outcomes={
                k: dict(Counter(str(x["actual"][k]) for x in rows))
                for k in ("formed", "delivered", "adopted", "verified")
            },
            exclusions=excludes,
            negative_cases=neg,
            sources=[x["id"] for x in rows],
            tasks=tasks,
            repositories=repos,
            controlled_tasks=0,
            maturity="Cross-task"
            if len(repos) >= 2
            else "Recurrent"
            if len(tasks) >= 2
            else "Candidate",
        )
        edges.extend([x["id"], "OBSERVED_INSTANCE", pid] for x in rows)
        edges.extend(
            [x["id"], "SUPPORTS_OBSERVED_FORMATION", pid]
            for x in rows
            if x["actual"]["formed"] is True
        )
        edges.extend([x, "COUNTEREXAMPLE_TO_GUARANTEED_PRODUCT", pid] for x in neg)
    original = read(BASE / "v287/relations.json")
    save(DEST / "organization_patterns.json", patterns)
    save(
        DEST / "dimension_index.json",
        dict(
            problem={
                axis: {k: sorted(v) for (ax, k), v in p.items() if ax == axis}
                for axis in ("project", "organization")
            },
            ordered_transformations=[dict(shape=k, cases=sorted(v)) for k, v in sorted(t.items())],
            axes={
                d: [c["id"] for c in records if c["dimensions"][d]["applied_positions"]]
                for d in old.DIMS
            },
        ),
    )
    save(
        DEST / "pattern_relations.json",
        dict(
            edges=edges,
            native_compose_or_conflict=[
                e for e in original["edges"] if e[1] in ("CONFLICTS_WITH", "COMPOSES_WITH")
            ],
            prior_menu_exclusions=original["semantic_exclusions"],
            combination="Only exact full ordered candidates accepted by native bind/compose.",
        ),
    )
    return patterns


def replay(records):
    new = []
    oldresults = read(BASE / "v288/results.json")
    frozen = {r["task"]: r for r in oldresults["rows"]}
    panel = read(BASE / "v288/protocol.json")
    counter = prior_trial.prev.eng.campaign.token_counter()
    by_id = {c["id"]: c for c in records}
    for r in panel["rows"]:
        idx = r["index"]
        state = read(BASE / "v288/states" / f"{idx}.json")
        key = r["instance_id"]
        picks = {a: dual.retrieve(records, state, a, r["repo"]) for a in ("R2", "R3")}
        ref = frozen[key]
        tok = {}
        material = prior_trial.prev.material(state)
        base = counter.measure(prior_trial.wire_options(material, []))["prompt_tokens"]
        for arm, hits in picks.items():
            cards = []
            shown = []
            for h in hits:
                source = by_id[h["source"]]
                card = dict(
                    option=h["choice"],
                    need=h["family"],
                    fit=h["applicability"],
                    why=h["reason"],
                    expected=source["expected"]["artifact"] or old.FAMILIES[h["family"]][2],
                )
                if arm == "R3":
                    card["exception"] = old.FAMILIES[h["family"]][1]
                if (
                    counter.measure(prior_trial.wire_options(material, cards + [card]))[
                        "prompt_tokens"
                    ]
                    - base
                    <= 180
                ):
                    cards.append(card)
                    shown.append(h)
            tok[arm] = dict(
                estimated=counter.measure(prior_trial.wire_options(material, cards))[
                    "prompt_tokens"
                ]
                - base,
                omitted=len(hits) - len(shown),
                cards=cards,
            )
            picks[arm] = shown
        mismatch = dual.relations(state)
        new.append(
            dict(
                task=key,
                site=ref["site"],
                repo=r["repo"],
                consensus=ref["consensus"],
                arms=dict(
                    R0=[],
                    R1=ref["arms"]["R1"],
                    **{a: [h["family"] for h in hits] for a, hits in picks.items()},
                ),
                picks=picks,
                token_account=tok,
                relations=mismatch,
            )
        )
    scores = {a: metrics(new, a) for a in ("R0", "R1", "R2", "R3")}
    for arm in ("R2", "R3"):
        scores[arm]["omitted_at_180"] = sum(row["token_account"][arm]["omitted"] for row in new)
        scores[arm]["mean_estimated_increment"] = sum(
            row["token_account"][arm]["estimated"] for row in new
        ) / len(new)
    native = {r["site"]: r for r in read(BASE / "v290/native/results.json")["rows"]}

    def agreed(row, verdict, category=None):
        return all(
            row[k]["verdict"] == verdict and (category is None or row[k]["category"] == category)
            for k in ("primary", "independent")
        )

    channels = [r for r in new if any(m["kind"] == "collaboration" for m in r["relations"])]
    observation = dict(
        channel_candidates=len(channels),
        both_confirmed_org=sum(
            agreed(native[r["site"]], "CONFIRMED", "organization") for r in channels
        ),
        both_normal_flagged=sum(agreed(native[r["site"]], "NORMAL") for r in channels),
        both_normal=sum(agreed(r, "NORMAL") for r in native.values()),
        both_org=sum(agreed(r, "CONFIRMED", "organization") for r in native.values()),
        candidate_kinds=Counter(m["kind"] for r in new for m in r["relations"]),
    )
    save(
        DEST / "historical_replay.json",
        dict(
            sites=len(new),
            scores=scores,
            rows=new,
            observation=observation,
            sample="Opened development panel. R1 is frozen. At most two unique families for the revised ranking. No newly adjudicated truth, OSA activation or model cost.",
        ),
    )
    return scores, observation


def run():
    DEST.mkdir(parents=True, exist_ok=True)
    records, evidence = cases()
    with (DEST / "experience_cases.jsonl").open("w") as f:
        for c in records:
            f.write(json.dumps(c, ensure_ascii=False, sort_keys=True) + "\n")
    save(DEST / "experience_evidence.json", evidence)
    pats = catalog(records)
    save(
        DEST / "retrieval_schema.json",
        dict(
            version="v291",
            case_states=["CHANGED", "UNCHANGED", "NOT_APPLICABLE", "UNKNOWN"],
            case_state_basis="Snapshots determine observed values. Successful operation positions are recorded separately even when a post-state is unavailable.",
            applicability=["Applicable", "Inapplicable", "Unknown"],
            native_menu="bind on captured revision; bind_live and native validator required for activation",
            unknown="can be retrieved; must identify missing evidence",
            retain="explicit historical KEEP with its own source",
            ranking="union of factual postings and ordered transformation postings, native binding, four equal-weight soft components. R3 adds limited recurrent support and counterexample discount; falls back to L1.",
            maturity=["Candidate", "Recurrent", "Cross-task", "Validated", "Deprecated"],
            validated=[],
            deprecated=[],
            L3=[],
        ),
    )
    scores, obs = replay(records)
    save(
        DEST / "summary.json",
        dict(
            cases=len(records),
            stages=Counter(c["stage"] for c in records),
            observed_after=sum(c["after_observed"] for c in records),
            axis_states=Counter(d["status"] for c in records for d in c["dimensions"].values()),
            patterns=len(pats),
            maturity=Counter(p["maturity"] for p in pats.values()),
            support_without_counterfactual=True,
            expected_complete=sum(all(c["expected"].values()) for c in records),
            axes={
                d: sum(bool(c["dimensions"][d]["applied_positions"]) for c in records)
                for d in old.DIMS
            },
            L3=0,
            replay_scores=scores,
            development_observer=obs,
            paid_calls=0,
            worker_runs=0,
            held_out_sites=0,
        ),
    )


if __name__ == "__main__":
    run()
