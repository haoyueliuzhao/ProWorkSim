"""Seal a task-disjoint confirmation after the owner-authority variant was found on the first blind panel."""

from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import verify_coordination_observer as exp
from adaptation_campaign import ROOT, account, digest, identity, read, rel, repo, save
from proworksim.software_fixed_organization_clone_v131 import clone_function

OUT = exp.ART / "r3"
DATA = exp.GEN / "confirmation"
PLAN = OUT / "protocol.json"
SALT = "public-organization-constraints-confirmation-3"
VERSIONS = (204, 205, 207, 208, 211, 212, 213, 216, 222, 224, 225, 226)
ORGANIZATION_TOOLS = {
    "add_collaboration",
    "assign_verification",
    "assign_work",
    "change_dependency",
    "begin_work",
    "send_message",
    "handoff_patch",
    "integrate_patch",
    "complete_work",
    "complete_evidence",
    "submit_integration",
    "open_patch_review",
    "org_review_patch",
}


def panel(excluded):
    available = defaultdict(list)
    for version in VERSIONS:
        root = ROOT / "runs" / f"software-benchmark-v{version}"
        for depth in (2, 3, 4):
            for f in sorted(root.glob("*/" * depth + "boundary.json")):
                ep = f.parent
                if any(
                    "sdk" in c or c == "restored" or c.startswith("score-")
                    for c in ep.relative_to(root).parts
                ):
                    continue
                result = ep / "result.json"
                ledger = ep / "model-ledger/ledger.json"
                if not (result.is_file() and ledger.is_file()):
                    continue
                task = read(result).get("instance_id")
                if (
                    not task
                    or task in excluded
                    or (read(ledger).get("known_actual_tokens") or 0) <= 0
                ):
                    continue
                if len(read(f)["outcomes"]) >= 8:
                    available[task].append((version, identity([SALT, rel(f)]), f))
    pools = {}
    stress = {}
    for t, choices in available.items():
        _, _, f = min(choices, key=lambda v: (-v[0], v[1]))
        raw = read(f)["outcomes"]
        sha = digest(f)
        pool = []
        wanted = set()
        for start in range(0, len(raw) - 3, 8):
            end = min(start + 8, len(raw))
            k = identity([SALT, rel(f), start, end])[:18]
            w = dict(
                id=k,
                task=t,
                repository=repo(t),
                source=rel(f),
                sha256=sha,
                first=start + 1,
                last=end,
            )
            pool.append(w)
            facts = exp.events(w, raw, exp.projection.public_action)
            if any(
                (e["tool"] in ORGANIZATION_TOOLS and e["status"] == "refused")
                or e["tool"] == "work_readiness"
                and e.get("ready") is False
                for e in facts
            ):
                wanted.add(k)
        pools[t] = sorted(pool, key=lambda w: identity([SALT, w["id"]]))
        stress[t] = [w for w in pools[t] if w["id"] in wanted]
    natural = exp.round_robin(pools, 24)
    used = {w["id"] for w in natural}
    targeted = exp.round_robin(
        {t: [w for w in ws if w["id"] not in used] for t, ws in stress.items()}, 16
    )
    return [
        dict(w, split=s)
        for s, ws in (("fresh_random", natural), ("fresh_refusal", targeted))
        for w in ws
    ]


def freeze():
    if PLAN.exists():
        return read(PLAN)
    earlier = read(exp.PLAN)
    excluded = {w["task"] for w in earlier["historical"] + earlier["fresh"]}
    fresh = panel(excluded)
    p = dict(
        earlier,
        historical=[],
        fresh=fresh,
        seed=SALT,
        version=exp.VERSION + "-confirm",
        opening_account=account(),
        spending_ceiling=earlier["spending_ceiling"],
        frozen_at=datetime.now(timezone.utc).isoformat(),
        excluded_task_count=len(excluded),
        implementation={k: digest(ROOT / k) for k in earlier["implementation"]}
        | {rel(__file__): digest(__file__)},
        selection=dict(
            versions=VERSIONS,
            random_max=24,
            stress_max=16,
            rule="Tasks disjoint from the original 47 and first 64 windows. Latest eligible real run per task, repository-independent hashed order, disjoint windows. Stress stratum contains any rejected public coordination tool or explicitly unready work. No prediction or label in selection.",
        ),
        revision="The same scoped organizational operation can be denied by the OSA-only graph boundary or by the actual package-owner boundary. Report the precise native code in both. New confirmations predicted before either reader; no grade, model solving or changes to permissions.",
    )
    save(PLAN, p)
    return p


def configured(fn):
    # The original two-reader reference protocol and physical cash meter are shared, with separate artifact identities.
    return clone_function(
        fn,
        {
            **vars(exp),
            "ART": OUT,
            "GEN": DATA,
            "PLAN": PLAN,
            "VERSION": exp.VERSION + "-confirm",
            "freeze": freeze,
            "capture": capture,
        },
    )


def capture(plan):
    return clone_function(exp.capture, {**vars(exp), "ART": OUT})(plan)


def retrospective():
    # Preserve both earlier freezes. These are now regression results, including the first, inspected new panel.
    earlier = read(exp.PLAN)
    truth = {k: v["label"] for k, v in read(exp.ART / "blind-reference.json")["rows"].items()}
    for part in exp.PARTS:
        truth.update(
            {k: v["label"] for k, v in read(exp.OLD / f"blind-review/final/{part}.json").items()}
        )
    counts = defaultdict(Counter)
    raws = {}
    rows = []
    for w in earlier["historical"] + earlier["fresh"]:
        path = w["source"]
        if path not in raws:
            if digest(ROOT / path) != w["sha256"]:
                raise ValueError("Changed original actions")
            raws[path] = read(ROOT / path)["outcomes"]
        lab = truth[w["id"]]
        hits = exp.predict(exp.events(w, raws[path], exp.projection.public_action))["alerts"]
        matched = [
            h
            for h in hits
            if lab["finding"] == "CONFIRMED" and set(lab["evidence_ids"]) & set(h["observed"])
        ]
        c = counts[w["split"]]
        c[lab["finding"]] += 1
        c["detected"] += bool(matched)
        c["normal_flagged"] += bool(hits) and lab["finding"] == "NORMAL"
        c["unknown_flagged"] += bool(hits) and lab["finding"] == "UNKNOWN"
        if hits:
            rows.append(
                dict(
                    id=w["id"],
                    split=w["split"],
                    finding=lab["finding"],
                    alerts=hits,
                    matched=[h["id"] for h in matched],
                )
            )
    save(
        OUT / "retrospective.json",
        dict(splits=counts, flagged=rows, first_blind_panel_used_for_revision=True),
    )


if __name__ == "__main__":
    command = sys.argv[1]
    if command == "freeze":
        capture(freeze())
    elif command == "review":
        configured(exp.review_fresh)(output=1800)
    elif command == "evaluate":
        configured(exp.evaluate)()
        retrospective()
