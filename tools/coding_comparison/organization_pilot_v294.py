"""Prospective protocol, experience views and public event units for the v294 pilot."""

from collections import defaultdict
from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from featurebench_observation_v292 import ROOT, DEST as FB, read, identity
from featurebench_observation_v292 import save as save
from review_featurebench_states_v292 import freeze_file
from proworksim import software_organization_dual_index as dual
from proworksim import software_organization_pattern_index as native
from proworksim.software_adaptation_memory import features
from proworksim import software_adaptive_opening as opening
from adaptation_campaign import digest
from initial_budget_v266 import db

V = "osa-task-evolution-v294"
DEST = ROOT / "artifacts" / V
GEN = ROOT / "runs/coding-baselines-25-20261130/generation" / V
VER = ROOT / "artifacts/osa-experience-v275"
BANK = ROOT / "artifacts/osa-conditional-index-v291/experience_cases.jsonl"
ARMS = ("K", "O0", "OE")
TEAM = 5_000_000
# The first four form the staged pilot. Selection uses public requirements and available environments.
PANEL = [
    ("sympy__sympy-16886", "single", "Correct one Morse mapping visible to users."),
    (
        "sphinx-doc__sphinx-11510",
        "dependency",
        "Trace include processing through the source-read event.",
    ),
    (
        "scikit-learn__scikit-learn-13142",
        "verification",
        "Compare fit_predict and predict across initializations.",
    ),
    (4, "single", "Check public Type Constraint equality against the stated interface."),
    ("astropy__astropy-14539", "multiple", "Compare FITS data and discrepancy reporting."),
    ("pylint-dev__pylint-6528", "multiple", "Connect recursive discovery and ignore behavior."),
    (
        "django__django-15375",
        "dependency",
        "Follow annotation, aggregation and default-value behavior.",
    ),
    ("sphinx-doc__sphinx-9367", "single", "Check the rendered one-element tuple."),
    ("pydata__xarray-6461", "verification", "Verify attribute preservation with a scalar operand."),
    (
        "pytest-dev__pytest-6197",
        "load_candidate",
        "Unnecessary collection creates work; team imbalance remains to be observed.",
    ),
    (6, "dependency", "Follow dependencies from Cargo metadata into Meson build targets."),
    (5, "verification", "Check metadata parsing and validation across the specified interfaces."),
]
MODES = ("one", "two", "on_request")


def cases():
    return [json.loads(line) for line in BANK.read_text().splitlines()]


def retrieval_state(state):
    """Resolve a native test-event reference in the public snapshot without creating evidence."""
    project = state["project_graph"]
    candidate = project.get("candidate_validation") or {}
    ref = candidate.get("exact_final_test")
    if not ref or isinstance(ref, dict):
        return state
    matches = [
        r
        for r in project.get("recent_public_test_receipts", [])
        if isinstance(r, dict)
        and type(ref) is int
        and r.get("test_sequence") == ref
        and r.get("source_reference") == candidate.get("source_reference")
        and r.get("tree_hash")
        and r["tree_hash"] == candidate.get("tree_hash")
    ]
    exact = None
    if len(matches) == 1:
        receipt = matches[0]
        exact = dict(receipt, passed=receipt.get("execution_status") == "PASSED")
    return dict(
        state,
        project_graph=dict(project, candidate_validation=dict(candidate, exact_final_test=exact)),
    )


def cards(records, stage, state, repo):
    if stage == "opening":
        tags = set(features(state))
        eligible = [c for c in records if c["stage"] == "opening" and c["repo"] != repo]
        ranked = sorted(
            eligible, key=lambda c: (-dual.overlap(tags, c["signature"]["project"]), c["id"])
        )
        chosen = []
        for c in ranked:
            if not tags.intersection(c["signature"]["project"]) or c["family"] in {
                v["family"] for v in chosen
            }:
                continue
            chosen.append(
                dict(
                    id=c["id"],
                    family=c["family"],
                    operations=[o["operation"] for o in c["operations"]],
                    common_public_features=sorted(tags.intersection(c["signature"]["project"])),
                    outcome=c["actual"],
                    evidence_level="historical opening case; structural analogy only",
                )
            )
            if len(chosen) == 2:
                break
        return chosen
    found = dual.retrieve(records, retrieval_state(state), "R3", repo)
    by_id = {c["id"]: c for c in records}
    result = []
    for hit in found:
        case = by_id[hit["source"]]
        assert case["repo"] != repo
        bound = native.bind(state, hit["choice"])
        result.append(
            dict(
                id=case["id"],
                pattern=hit["pattern"],
                choice=hit["choice"],
                family=hit["family"],
                dimensions=sorted({o["dimension"] for o in bound["operations"]}),
                applicability=hit["applicability"],
                reason=hit["reason"],
                exception=native.FAMILIES[hit["family"]][1],
                expected=case["expected"]["artifact"],
                outcome=case["actual"],
                evidence_level="candidate; prior occurrence is not proof of benefit",
            )
        )
    return result


def task_rows():
    verified = {r["instance_id"]: r for r in read(VER / "intake.json")["rows"]}
    fb = read(FB / "protocol.json")["rows"]
    return [
        dict(
            verified[key] if isinstance(key, str) else fb[key],
            benchmark="Verified" if isinstance(key, str) else "FeatureBench",
            stratum=stratum,
            public_basis=description,
            exposure=MODES[i % 3],
            pilot=i < 4,
        )
        for i, (key, stratum, description) in enumerate(PANEL)
    ]


def packet(row):
    if row["benchmark"] == "Verified":
        return read(VER / "inputs" / (row["instance_id"] + ".json"))
    cfg = read(row["configuration"]["path"])["public_task"]
    # Only public task material and the actual baseline manifest may supply planner context.
    base = read(FB / "protocol.json")["rows"][row["index"]]
    folder = (
        ROOT
        / "runs/osa-featurebench-observation-v292/workers"
        / str(row["index"])
        / "episode/actor"
    )
    meta = read(folder / "source-manifest.json")["tasks"][0]
    files = read(folder / "initial-tree.json")["files"]
    issue = cfg["problem_statement"]
    paths = sorted(p for p in files if p.endswith(".py") and p in issue)[:12]
    from hashlib import sha256

    code = [
        dict(
            id=f"F{i}",
            kind="file",
            path=p,
            sha256=sha256(files[p].encode()).hexdigest(),
            symbols=[],
            basis="literal path in public issue and current masked tree",
        )
        for i, p in enumerate(paths, 1)
        if isinstance(files[p], str)
    ]
    template = read(VER / "inputs/sympy__sympy-16886.json")
    return dict(
        task=row["instance_id"],
        repo=row["repo"],
        base_commit=cfg["base_commit"],
        base_tree=meta["tree_sha256"],
        issue=issue,
        repository_roots=sorted({p.split("/")[0] for p in files})[:60],
        code=code,
        relations=[],
        confirmed_prerequisites=[],
        test_entry="repository public pytest",
        obligations=base["requirements"],
        member_pool=template["member_pool"],
        candidate_member=template["candidate_member"],
        team_tokens=TEAM,
        final_signer=opening.A,
    )


def freeze():
    path = DEST / "protocol.json"
    if path.exists():
        return read(path)
    rows = task_rows()
    assert len(rows) == 12 and len({r["repo"] for r in rows}) >= 8
    byrepo = {r["repo"] for r in rows}
    for r in rows:
        pk = packet(r)
        assert pk["task"] == r["instance_id"] and pk["repo"] == r["repo"]
        opening.compile_plan(pk, opening.fixed(pk))
        freeze_file(DEST / "public-inputs" / (r["instance_id"] + ".json"), pk)
        r["input_sha256"] = identity(pk)
    ledger = read(FB / "protocol.json")["opening_account"]["ledger"]
    with db(ROOT / ledger) as c:
        paid, held = c.execute(
            "select coalesce(sum(case when status='settled' then amount else 0 end),0),coalesce(sum(case when status='pending' then amount else 0 end),0) from calls"
        ).fetchone()
    assert not held
    pilot = [r for r in rows if r["pilot"]]
    audit = sorted(
        ([r["instance_id"], a] for r in pilot for a in ARMS),
        key=lambda x: identity(["v294-trajectory-audit-1", x]),
    )[:3]
    rule = dict(
        rows=rows,
        pilot=[r["instance_id"] for r in pilot],
        repos=sorted(byrepo),
        arms=ARMS,
        team_tokens=TEAM,
        model="DeepSeek Flash nonthinking; two initial workers, third eligible under native contract",
        ledger=ledger,
        opening_paid=paid,
        opening_pending=held,
        batch_available_yuan=200,
        cash_ceiling=paid + 200_000_000_000,
        reserve_per_triple=120_000_000_000,
        experience_bank_sha256=digest(BANK),
        audit_sample=audit,
        decision="Double review is quality control, never an admission veto. Keep v292/v293 results as historical.",
        estimand="K vs O0 bundles initial and subsequent organization. O0 vs OE includes card presentation and any lookup cost. Rank modes rotate by task and are descriptive in pilot.",
        paired="First genuine actionable event in OE; save before decision. Same-restored-state KEEP vs experienced policy; no synthetic incidents, no substituting full-run rates. Up to six across campaign.",
        finances="Common prefix charged once physically; each logical continuation inherits opening, previous OSA and Worker use. No API retrieval except optional second-card decision. Blocks admitted sequentially; Phase 3 requires pilot re-costing.",
        outcomes=[
            "official_code",
            "official_legal_delivery",
            "time",
            "provider_usage",
            "active_members",
            "ordered_deltas",
            "new_product",
            "received",
            "adopted",
            "same_version_validation",
            "obligation_progress",
        ],
        execution_evidence="Record facts immediately; separate request state, actual obstruction, and attributable remedy. Normal, censored, and technical outcomes retained.",
        benchmark_mix="9 Verified, 3 FeatureBench. Source audit category table implies 14 tasks; total 12 takes precedence. A task may have multiple opportunities. Historical development tasks explicitly reused.",
        old_scores_used_for_selection=False,
        experience_updates="append-only development candidates, no intra-batch promotion",
        low_evidence_dimensions=["D0", "D4"],
        cn=False,
        training=False,
    )
    freeze_file(path, rule)
    return rule


def eligible_opening(row):
    base = read(DEST / "public-inputs" / (row["instance_id"] + ".json"))
    if identity(base) != row["input_sha256"]:
        raise ValueError("Sealed original input changed")
    amendment = read(DEST / "opening-pool-amendment.json")
    expected = amendment["corrected_inputs"].get(row["instance_id"])
    if expected:
        base["candidate_member"] = amendment["candidate_member"]
        if identity(base) != expected:
            raise ValueError("Amended input does not match pre-dispatch seal")
    return base


def amend_opening_pool():
    path = DEST / "opening-pool-amendment.json"
    if path.exists():
        return read(path)
    plan = freeze()
    member = dict(
        id=opening.C,
        active=False,
        eligible=True,
        conditions="distinct executable work, a recipient, a funded turn and an exit condition",
    )
    corrected = {}
    prior = []
    for row in plan["rows"]:
        t = row["instance_id"]
        if any((GEN / a / t / "started.json").exists() for a in ARMS):
            prior.append(t)
            continue
        pk = read(DEST / "public-inputs" / (t + ".json"))
        pk["candidate_member"] = member
        corrected[t] = identity(pk)
    amendment = dict(
        prior_dispatches=prior,
        corrected_inputs=corrected,
        candidate_member=member,
        reason="Legacy packet had no eligible flag at opening; dynamic membership remains active in all OSA arms. No paid retries.",
    )
    freeze_file(path, amendment)
    return amendment


def event_replay():
    import gzip

    with gzip.open(FB / "public-states.jsonl.gz", "rt") as f:
        states = {a["site"]: a["state"] for line in f if (a := json.loads(line))}
    histories = defaultdict(list)
    for f in (FB / "predictions").glob("*.json"):
        row = read(f)
        if any(m.startswith("v293-") for m in row["roles"]):
            histories[row["task"]].append((row["opportunity"], states[row["key"]]))
    events = {}
    normal = 0
    for task, points in histories.items():
        for step, state in sorted(points, key=lambda p: p[0]):
            current = dual.relations(state)
            normal += not current
            for v in current:
                k = identity([task, v["kind"], v["scope"], v.get("request", v["evidence"])])
                event = events.setdefault(
                    k,
                    dict(
                        task=task,
                        kind=v["kind"],
                        scope=v["scope"],
                        request=v.get("request"),
                        sightings=[],
                        first_observed_step=step,
                        resolution="unconfirmed_at_prefix_end",
                        impact="requires_downstream_evidence",
                    ),
                )
                event["sightings"].append(dict(step=step, evidence=v["evidence"]))
    return dict(
        tasks=len(histories),
        windows=sum(map(len, histories.values())),
        candidate_free_windows=normal,
        occurrences=sum(len(e["sightings"]) for e in events.values()),
        events=list(events.values()),
    )


if __name__ == "__main__":
    p = freeze()
    replay = event_replay()
    check = []
    for r in p["rows"]:
        pk = packet(r)
        selected = cards(cases(), "opening", pk, r["repo"])
        check.append(
            dict(task=r["instance_id"], cards=[x["id"] for x in selected], baseline_legal=True)
        )
    freeze_file(
        DEST / "zero-api-controls.json", dict(model_calls=0, openings=check, passive_replay=replay)
    )
    print(len(p["rows"]), len(p["repos"]), replay["occurrences"], len(replay["events"]))
