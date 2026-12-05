"""Paired, stage-isolated test of frozen opening and response experience on twenty distinct tasks."""

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import organization_learning_v280 as eng
import run_organization_openings_v281 as previous
import validate_adaptation_decisions as old
from organization_learning_v280 import ART, GEN, ROOT, read, save, identity, digest, rel
from proworksim import software_verification_access as access
from proworksim.software_fixed_organization_clone_v131 import clone_function

OUT = ART / "v283"
SALT = "organization-memory-v283-original-task-blocks-r1"
ARMS = {"A": (False, False), "B": (True, False), "C": (False, True), "D": (True, True)}
CAP = 100_000
OPENING = (
    eng.design.BASE_PROMPT
    + " When an independent reviewer is asked to review the owner's candidate, the controller can arrange publication of that exact version using an immutable patch. Keep all responsibility and evidence checks."
)
MEASURES = (
    "grounded_in_public_state",
    "feasible_first_action",
    "obligation_preservation",
    "expected_independent_value",
)
PREVIOUS_DIRS = (
    "osa-full25-v265",
    "osa-closeout25-v1",
    "osa-contract-v252",
    "osa-coverage-fail12-v1",
    "osa-react-v264",
    "osa-structural-pair-v260",
    "osa-remaining9-v271",
    "osa-gap3-v268",
    "osa-organization-v273",
)


def public_openings():
    dest = OUT / "public-intake"
    old_sites = previous.final_panel()["rows"]
    excluded = {}
    for row in old_sites:
        p = read(ROOT / row["packet"])
        excluded.setdefault(p["repo"], set()).add(
            p["task"].split(".lv")[0] if row["dataset"] == "FeatureBench" else p["base_commit"]
        )
    pool = previous.public_pool()
    by = defaultdict(list)
    for r in pool:
        p = r["packet"]
        feature = p["task"].split(".lv")[0] if r["dataset"] == "FeatureBench" else p["base_commit"]
        if feature not in excluded.get(p["repo"], set()) and r["strata"]:
            by[p["repo"]].append(r)
    rows = []
    for i, (repo, entries) in enumerate(sorted(by.items())):
        r = min(entries, key=lambda e: identity([SALT, e["packet"]["task"]]))
        p = r["packet"]
        f = dest / "original" / f"{i:02}.json"
        save(f, p)
        rows.append(
            dict(
                index=i,
                task=p["task"],
                repo=repo,
                dataset=r["dataset"],
                source=r["source"],
                public_row=r["line"],
                row_hash=r["source_row_sha256"],
                stratum=r["strata"][0],
                packet=rel(f),
                packet_hash=identity(p),
                prior_organization_repository=False,
                benchmark_intake_exposure=True,
            )
        )
    if len(rows) != 10:
        raise ValueError("Not ten new task identities in ten repositories")
    raw = dict(
        rows=rows,
        salt=SALT,
        selection="One source-hash-selected previously untested task per repository. Source public intake and v281 repository exposure are recorded. Feature siblings of v281 are excluded.",
    )
    normalize = clone_function(
        previous.final_panel, {**vars(previous), "DEST": dest, "intake": lambda: raw}
    )
    return [
        dict(
            task=r["task"],
            repo=r["repo"],
            stage="opening",
            input=r["packet"],
            digest=digest(ROOT / r["packet"]),
            exposure="Different task; repository tested at v281, outside experience discovery.",
        )
        for r in normalize()["rows"]
    ]


def response_sites():
    prior = read(eng.OLD / "history/index.json")["repositories"]
    excluded = {r["task"] for r in read(eng.OLD / "decisions/protocol.json")["rows"]} | {
        r["task"] for r in read(eng.PILOT / "protocol.json")["blocks"]
    }
    tasks = defaultdict(list)
    for folder in PREVIOUS_DIRS:
        for f in (eng.RUN / "generation" / folder).glob("*/*/episode/decisions/*/state.json"):
            t = f.parents[3].name
            repo = t.rpartition("-")[0].replace("__", "/")
            if t in excluded or prior.get(repo) not in ("revision", "holdout"):
                continue
            d = read(f)
            if (
                d.get("candidates")
                and d.get("project_graph")
                and d["resources"]["available_tokens"] >= CAP
            ):
                tasks[repo, t].append((folder, int(f.parent.name), f))
    grouped = defaultdict(list)
    for (repo, t), paths in tasks.items():
        grouped[repo].append((t, paths))
    for repo in grouped:
        grouped[repo].sort(key=lambda e: identity([SALT, e[0]]))
    selected = []
    for depth in range(max(map(len, grouped.values()))):
        for repo, group in sorted(grouped.items()):
            if depth >= len(group):
                continue
            t, paths = group[depth]
            folder, step, f = min(paths, key=lambda a: (identity([SALT, a[0]]), a[1], str(a[2])))
            d = read(f)
            selected.append(
                dict(
                    stage="response",
                    repo=repo,
                    task=t,
                    input=rel(f),
                    digest=digest(f),
                    step=step,
                    prior_batch=folder,
                    graph=identity(d["organization_graph"]),
                    menu=identity(d["candidates"]),
                    exposure="Historical native decision from "
                    + prior[repo]
                    + " repository; prior v278/v279 comparison tasks and experience-building repositories excluded.",
                )
            )
            if len(selected) == 10:
                return selected
    raise ValueError("Fewer than ten distinct eligible native source tasks")


def freeze():
    target = OUT / "protocol.json"
    if target.exists():
        return read(target)
    q = read(previous.DEST / "results.json")
    if (
        "experience" not in q["common_supported_factors"]
        or not (ART / "v282/cross-family.json").exists()
    ):
        raise ValueError("Cross-family opening evidence and independent window assessment required")
    rows = public_openings() + response_sites()
    if len({r["task"] for r in rows}) != 20:
        raise ValueError("Duplicate task in paired panel")
    start = eng.campaign.account()
    cap = eng.freeze()["spending_ceiling"]
    worst = len(rows) * 4 * CAP * 8000
    if start["pending"] or start["paid"] + worst > cap:
        raise ValueError("Insufficient whole-batch admission")
    p = dict(
        rows=rows,
        arms=ARMS,
        model="DeepSeek Flash, non-thinking, common within all arms",
        per_decision_tokens=CAP,
        starts_at=start["paid"],
        generation_escrow=worst,
        cash_cap=min(cap, start["paid"] + worst),
        library=read(ART / "library.json")["revision"],
        implementation={
            rel(f): digest(f)
            for f in [
                Path(__file__),
                Path(eng.memory.__file__),
                Path(eng.design.__file__),
                Path(access.__file__),
                Path(old.__file__),
            ]
        },
        blind=dict(
            dimensions=MEASURES,
            range=[0, 2],
            quality="Identical rubric for both stages. Native rejection/fallback scores zero; rating missing bounds 0 to 8. Plain and resource-harm faults recorded separately.",
            main_contrast="Within each state, average the two arms offered the relevant memory versus the two arms not offered it, then average within each repository and average repositories. For pilot adoption of response memory, look for positive paired response quality without increased clear harm in independent judgments.",
            limitations="A phase-irrelevant card is never shown. This design estimates separate stage effects; it cannot identify a causal end-to-end interaction or official delivery.",
        ),
        control="All four arms start at each identical signed state. No v282 hypotheses are promoted. No deployed organization is changed and no Worker is called.",
        sources=[digest(previous.DEST / "results.json"), digest(ART / "v282/cross-family.json")],
    )
    save(target, p)
    return p


def run_site(row, arm, p, lib):
    site = identity([SALT, row["stage"], row["task"]])[:16]
    f = OUT / "decisions" / arm / (site + ".json")
    if f.exists():
        return read(f)
    src = ROOT / row["input"]
    state = read(src)
    if digest(src) != row["digest"]:
        raise ValueError("Original decision evidence changed")
    label = "v283-memory-" + arm
    stage = row["stage"]
    active = ARMS[arm][0 if stage == "opening" else 1]
    cards = eng.memory.retrieve(lib, stage, state) if active else []
    client = old.DecisionClient(
        GEN / "v283" / arm / site,
        dict(index=site, instance_id=row["task"]),
        label,
        CAP,
        p["cash_cap"],
    )
    start = time.time()
    r = dict(
        site=site,
        task=row["task"],
        repo=row["repo"],
        stage=stage,
        arm=arm,
        input=row["digest"],
        cards=cards,
        status="technical_unknown",
    )
    try:
        if stage == "opening":
            material = dict(
                public_project={**state, "task": "anonymous-task"}, organization_experience=cards
            )
            wire = old.request(OPENING, material, eng.design.schema(state), "submit_organization")
            wire["max_tokens"] = 4500
            body = client.ask(wire, "opening")
            r["status"] = "invalid"
            proposal = eng.design.parse(body)
            r["proposal"] = proposal
            resolved = access.resolve(state, proposal)
            r.update(
                status="valid",
                plan=resolved["plan"],
                routes=resolved["routes"],
                operations=resolved["operations"],
            )
        else:
            engine = old.managed.policy if "execution_access" in state else old.historical

            def ask(wire, phase):
                return client.ask(old.add_memories(wire, cards), phase)

            proposed, trace = engine.assess(state, ask)
            r.update(
                status="invalid",
                proposal=proposed,
                phases=[{k: v.get(k) for k in ("phase", "status")} for v in trace],
            )
            engine.compile_choice(state, proposed)
            candidate = state["candidates"].get(proposed["choice"], {})
            r.update(
                status="controller_fallback"
                if any(v.get("phase") == "controller_abstention" for v in trace)
                else "valid",
                choice=proposed["choice"],
                operations=candidate.get("operations", []),
            )
    except Exception as exc:
        r["error"] = str(exc).splitlines()[0][:530]
    r["literal_citations"] = [c["id"] for c in cards if c["id"] in json.dumps(r.get("proposal"))]
    r["elapsed_s"] = time.time() - start
    save(f, r)
    return r


def run():
    p = freeze()
    if any(digest(ROOT / f) != h for f, h in p["implementation"].items()):
        raise ValueError("Frozen v283 sources changed")
    lib = eng.memory.load(eng.LIBRARY, p["library"])
    jobs = [(r, a) for r in p["rows"] for a in p["arms"]]
    with ThreadPoolExecutor(12) as pool:
        rows = list(pool.map(lambda j: run_site(*j, p, lib), jobs))
    save(
        OUT / "generation.json",
        dict(planned=len(jobs), actual=len(rows), by_status=Counter(r["status"] for r in rows)),
    )


if __name__ == "__main__":
    {"freeze": freeze, "run": run}[sys.argv[1]]()
