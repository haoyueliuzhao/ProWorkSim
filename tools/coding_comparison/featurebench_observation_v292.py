"""Outcome-blind registration of the FeatureBench retrieval and passive-observation study."""

from collections import Counter, defaultdict
from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import organization_learning_v280 as eng
from organization_learning_v280 import ROOT, read, save, digest, identity
from proworksim.software_benchmark_candidates_v054 import reference

OLD = ROOT / "artifacts/osa-conditional-index-v291"
DEST = ROOT / "artifacts/osa-featurebench-observation-v292"
RUN = ROOT / "runs/osa-featurebench-observation-v292"
PLAN = DEST / "protocol.json"
SALT = "v292-featurebench-cross-repository-20261205-1"


def freeze():
    if PLAN.exists():
        return read(PLAN)
    previous = read(OLD / "featurebench-12-summary.json")
    if previous["admitted"] != 12:
        raise ValueError("Missing repository qualification")
    d = read(OLD / "featurebench-environment.json")
    profile = {r["repo"]: r for r in previous["rows"]}
    public = ROOT / "runs/benchmark-intake-20261130/public/FeatureBench/test.jsonl"
    groups = defaultdict(list)
    for line in public.open():
        r = json.loads(line)
        repo = r["repo"]
        if repo not in profile or not r["instance_id"].endswith(".lv1"):
            continue
        groups[repo].append(r)
    for rows in groups.values():
        rows.sort(key=lambda r: identity([SALT, r["instance_id"]]))
    ordered = sorted(groups, key=lambda repo: identity([SALT, repo]))
    panel = [
        groups[r][depth]
        for depth in range(max(map(len, groups.values())))
        for r in ordered
        if depth < len(groups[r])
    ][:48]
    rank = lambda r: identity([SALT, "phase", r["instance_id"]])
    phases = {
        r["instance_id"]: ("early" if i < 12 else "middle" if i < 32 else "integration")
        for i, r in enumerate(sorted(panel, key=rank))
    }
    # Assign whole repositories to three arms; each four-repo pool has enough distinct tasks.
    splits = [[], [], []]
    counts = [0, 0, 0]
    for repo, num in Counter(r["repo"] for r in panel).most_common():
        i = min(
            (j for j in range(3) if len(splits[j]) < 4),
            key=lambda j: (counts[j], len(splits[j]), j),
        )
        splits[i].append(repo)
        counts[i] += num
    pick = {}
    for name, repos in zip(("discovery", "revision", "holdout"), splits):
        candidates = [r for r in panel if r["repo"] in repos]
        chosen = [next(r for r in candidates if r["repo"] == repo) for repo in repos]
        chosen.append(next(r for r in candidates if r not in chosen))
        for r in chosen:
            pick[r["instance_id"]] = name
    rows = []
    for i, r in enumerate(panel):
        case = r["instance_id"]
        blind = "fb-" + identity([SALT, case])[:16]
        issue = r["problem_statement"]
        cuts = [j for j in range(1, len(issue) - 1) if issue[j] == "\n"]
        cut = min(cuts, key=lambda j: abs(j - len(issue) // 2))
        prep = profile[r["repo"]]
        meta = d["images"][prep["image"]]
        cfg = RUN / "public-configs" / (str(i) + ".json")
        # Never expose FeatureBench instance IDs (they encode selected tests), masking files or grader arguments.
        save(
            cfg,
            dict(
                public_task=dict(
                    instance_id=blind,
                    repo=r["repo"],
                    base_commit=r["base_commit"],
                    problem_statement=issue,
                ),
                public_test_entry=dict(
                    argv=[
                        "/opt/miniconda3/envs/testbed/bin/python",
                        "-m",
                        "pytest",
                        "-rA",
                        "--tb=short",
                        "--color=no",
                    ]
                ),
            ),
        )
        rows.append(
            dict(
                index=i,
                instance_id=blind,
                original_task=case,
                repo=r["repo"],
                configuration=reference(cfg),
                source_commit=r["base_commit"],
                image=meta["config"],
                manifest=meta["manifest"],
                gpu=prep["gpu_required"],
                phase=phases[case],
                split=pick.get(case),
                requirements=[
                    dict(id=f"scope_{j}", exact_public_quote=t)
                    for j, t in enumerate((issue[:cut], issue[cut:]), 1)
                ],
            )
        )
    cash = eng.campaign.account()
    end = min(eng.freeze()["spending_ceiling"], cash["paid"] + 100_000_000_000)
    assert (
        not cash["pending"]
        and end - cash["paid"] == 100_000_000_000
        and len(rows) == 48
        and len(set(r["original_task"] for r in rows)) == 48
    )
    data = dict(
        rows=rows,
        opening_account=cash,
        spending_ceiling=end,
        prefix_ceiling=end - 20_000_000_000,
        review_ceiling=end,
        batch_yuan=100,
        stage_targets=dict(early=12, middle=20, integration=16),
        distribution=Counter(r["repo"] for r in rows),
        v293_split={
            k: sorted({r["repo"] for r in rows if r["split"] == k})
            for k in ["discovery", "revision", "holdout"]
        },
        registered_windows=[4, 8, 12, 16],
        max_opportunities=dict(early=4, middle=18, integration=32),
        model="deepseek-flash non-thinking, native managed FREE2, no strategy activation, one shared worker trajectory per task, 5M team tokens maximum",
        stages="First nonterminal state: early at step >=4 before authored work; middle on authored work or a version-bound public test; integration on a fixed patch or a genuine handover/integration. Later cut is not a substitute for a missing milestone. A passive-task prefix may continue to step 16.",
        reference="Separate sealed Codex/DeepSeek need assessments before options, no outcome, card or arm identity. Unassessed or disputed options excluded from strict estimates and reported.",
        primary="Compare distinct native options at k=2 in same state; extra cross-repo families and unknowns separately. Pool counts and give equal-repository result.",
        gates=dict(
            recall="R3 strict recall@2 > R2 pooled and in more than half comparable repositories, no more definite false positives than R2, and F1 >= R1",
            normal="among consensus normal sites, correctly retaining or returning empty no lower than R2; no estimable denominator means inconclusive",
            agreement="both layers observed agreement >=0.70 and Cohen kappa >=0.40 with sufficient category variation; missing or degenerate kappa means inconclusive",
            mapping="all returned options must bind to current native state; all 48 prespecified sites needed for formal full-panel conclusion",
        ),
        sources={
            str(f.relative_to(ROOT)): digest(f)
            for f in [
                public,
                OLD / "qualification.json",
                OLD / "next-stage-design.json",
                OLD / "featurebench-12-summary.json",
            ]
        },
        cn=False,
        training=False,
        official_grading=False,
    )
    save(PLAN, data)
    return data


if __name__ == "__main__":
    p = freeze()
    print(len(p["rows"]), p["distribution"], p["v293_split"], p["opening_account"]["paid"])
