"""Summarize menu reach, model choices and supplier usage with separate denominators."""

from collections import Counter
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[2]
RUN = ROOT / "runs/coding-baselines-25-20261130/generation"
ART = ROOT / "artifacts"


def read(path):
    return json.loads(path.read_bytes())


def summarize(version):
    protocol = read(ART / version / "protocol.json")
    results = read(ART / version / "decisions.json")
    rows = {(r["task"], r["arm"]): r for r in results["rows"]}
    assert set(rows) == {
        (task, arm) for task in protocol["cases"] for arm in ("existing", "expanded")
    }
    summary = {}
    for kind in ("single", "multiple", "fixture"):
        cases = {k: s for k, s in protocol["cases"].items() if s["kind"] == kind}
        arms = {}
        for arm in ("existing", "expanded"):
            candidates = Counter()
            exposure = Counter()
            outcomes = Counter()
            families = Counter()
            usage = Counter()
            offered_states = []
            for task, spec in cases.items():
                menu = spec["arms"][arm]
                candidates.update(menu["dimensions"])
                exposure.update(menu["dimensions"].keys())
                if any(k != "existing" for k in menu["families"]):
                    offered_states.append(task)
                r = rows[task, arm]
                outcomes[
                    r.get("action", "unknown" if "technical_unknown" in r else "rejected")
                ] += 1
                if r.get("family"):
                    families[r["family"]] += 1
                dest = RUN / version / "calls" / task / arm / "response.json"
                if dest.is_file():
                    u = read(dest)["usage"]
                    usage.update(
                        {
                            k: u[k]
                            for k in (
                                "prompt_tokens",
                                "completion_tokens",
                                "total_tokens",
                                "prompt_cache_hit_tokens",
                            )
                        }
                    )
                    assert r["tokens"] == u["total_tokens"]
            arms[arm] = dict(
                states=len(cases),
                offered_new_in=offered_states,
                dimension_candidates=candidates,
                dimension_states=exposure,
                outcomes=outcomes,
                compiled=len(cases) - outcomes["rejected"] - outcomes["unknown"],
                selected_families=families,
                supplier_usage=usage,
            )
        joint = Counter()
        for t in cases:
            left = rows[t, "existing"]["compiled"]
            right = rows[t, "expanded"]["compiled"]
            joint[
                ("both" if right else "existing_only")
                if left
                else ("expanded_only" if right else "neither")
            ] += 1
        summary[kind] = dict(arms=arms, paired_compilation=joint)
    actual = {
        a.split("/")[-1]: dict(calls=n, tokens=tok, cny=cost / 1e9)
        for a, status, n, tok, cost in results["ledger"]
        if status == "settled"
    }
    assert sum(a["tokens"] for a in actual.values()) == sum(
        r.get("tokens", 0) for r in rows.values()
    )
    return dict(groups=summary, settled=actual)


def new_menu_inventory(version):
    protocol = read(ART / version / "protocol.json")
    decisions = {
        r["task"]: r
        for r in read(ART / version / "decisions.json")["rows"]
        if r["arm"] == "expanded"
    }
    inventory = []
    for task, spec in protocol["cases"].items():
        state = read(RUN / version / "states" / task / "expanded.json")
        result = decisions[task]
        facts = state["project_graph"]["structural_facts"]
        added = {
            cid: {
                k: c[k]
                for k in (
                    "family",
                    "operations",
                    "producer",
                    "consumer",
                    "artifact",
                    "next_action",
                    "completion_evidence",
                )
            }
            for cid, c in state["candidates"].items()
            if c.get("family")
        }
        inventory.append(
            dict(
                task=task,
                stratum=spec["stratum"],
                source=spec["origin"],
                work=state["organization_graph"]["work"],
                active_members=facts["available"],
                owner_versions=facts["owner_versions"],
                handoffs=facts["handoffs"],
                new_choices=added,
                decision=result.get("action", "unreleased"),
                selected=result.get("choice"),
                selected_new_family=result.get("family"),
            )
        )
    return inventory


if __name__ == "__main__":
    revisions = ["osa-structural-v260", "osa-structural-v260-1"]
    audit = {v: summarize(v) for v in revisions}
    dest = ART / revisions[-1] / "audit.json"
    dest.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n")
    inventory = ART / revisions[-1] / "new-candidates.json"
    inventory.write_text(
        json.dumps(new_menu_inventory(revisions[-1]), ensure_ascii=False, indent=2) + "\n"
    )
