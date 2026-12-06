"""Register the v301 factorial pilot before generation; prepare public inputs and controls separately."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from organization_pilot_v294 import ROOT, TEAM, identity, digest, freeze_file, read, save, opening
from prepare_initial_panel_v266 import source_packet
from initial_budget_v266 import create
from run_offline_scorer_v096 import launch_spec

V = "osa-lifecycle-v301"
DEST = ROOT / "artifacts" / V
GEN = ROOT / "runs/coding-baselines-25-20261130/generation" / V
PLAN = DEST / "protocol.json"
ARMS = ("K", "O-Init", "O-Dynamic", "O-Full")
TASKS = [
    (
        "pytest-dev__pytest-10051",
        "regression",
        'assert caplog.get_records("call") == caplog.records',
    ),
    (
        "pydata__xarray-3151",
        "integration",
        "\x60combine_by_coords\x60 should return without error.",
    ),
    ("astropy__astropy-12907", "nested components", "separability_matrix(m.Pix2Sky_TAN() & cm)"),
    ("matplotlib__matplotlib-13989", "single public plotting interface", "density=True"),
    ("scikit-learn__scikit-learn-10844", "numeric boundary", "RuntimeWarning"),
    (
        "sphinx-doc__sphinx-10323",
        "document rendering and whitespace",
        "Produces the following valid xml, which is indented poorly:",
    ),
    ("sympy__sympy-12096", "recursive evaluation", "print(f(g(2)).evalf())"),
    (
        "django__django-10554",
        "composed queries and derived ordering",
        "Union queryset with ordering",
    ),
]


def invoke(script, *args):
    cmd, env = launch_spec([str(Path(__file__).with_name(script)), *args])
    return subprocess.run(cmd, env=env, cwd=ROOT).returncode


def prepare():
    if PLAN.exists():
        return read(PLAN)
    wanted = {t for t, _, _ in TASKS}
    cfgs = {}
    for path in (ROOT / "runs/software-benchmark-v064/full-verified-r1/configs").glob("*.json"):
        cfg = read(path)
        if cfg["instance_id"] in wanted and cfg["group_id"] == "DEEPSEEK_PROJECT_B5000K":
            cfgs[cfg["instance_id"]] = (path, cfg)
    rows = []
    for index, (iid, stratum, quote) in enumerate(TASKS):
        path, cfg = cfgs[iid]
        task = cfg["public_task"]
        m = read(cfg["scorer_request_base"]["baseline_mapping"]["path"])
        issue = task["problem_statement"]
        title = issue.splitlines()[0].strip()
        if (
            quote not in issue
            or not cfg["public_test_entry"]["admitted"]
            or cfg["hidden_material_in_actor_payload"]
            or not m["actor_tree_equals_official_tree"]
            or task["base_commit"] != m["dataset_base"]
        ):
            raise ValueError("Unqualified public source: " + iid)
        rows.append(
            dict(
                index=index,
                instance_id=iid,
                repo=task["repo"],
                benchmark="Verified",
                exposure="one",
                stratum=stratum,
                base_commit=task["base_commit"],
                image_name=cfg["scorer_request_base"]["image"]["image_id"],
                configuration=dict(path=str(path), bytes=path.stat().st_size, sha256=digest(path)),
                actor_image=m["actor_image_id"],
                actor_head=m["actor_head"],
                base_tree=m["actor_tree"],
                requirements=[
                    dict(id=f"R{i + 1}", exact_public_quote=v)
                    for i, v in enumerate(dict.fromkeys([title, quote]))
                ],
            )
        )
    GEN.mkdir(parents=True, exist_ok=True)

    def source(row):
        source_packet(row, generation=GEN, artifacts=GEN, container_label="proworksim.v301.intake")
        pk = read(GEN / "inputs" / (row["instance_id"] + ".json"))
        # Every initial graph starts with two members. Third member remains available at later changes.
        pk["candidate_member"] = dict(
            id=opening.C,
            active=False,
            eligible=False,
            conditions="Two-person opening; third seat available to authorized midtask changes.",
        )
        opening.compile_plan(pk, opening.fixed(pk))
        freeze_file(DEST / "inputs" / (row["instance_id"] + ".json"), pk)
        return dict(row, input_sha256=identity(pk))

    with ThreadPoolExecutor(2) as pool:
        rows = list(pool.map(source, rows))
    data = dict(
        version=V,
        rows=rows,
        pilot=[r["instance_id"] for r in rows],
        arms=list(ARMS),
        team_tokens=TEAM,
        repetitions=[rows[0]["instance_id"], rows[2]["instance_id"]],
        ancestor="first funded O-Full non-neutral proposal on actual public evidence, before activation; retain rejections",
        experience=False,
        cn=False,
        cap_yuan=300,
        cash_ceiling=300_000_000_000,
        reserve_per_block=160_000_000_000,
        ledger=str((GEN / "cash.sqlite").relative_to(ROOT)),
        main_endpoint="explicitly finished and officially resolved",
        secondary="official resolved terminal integration tree",
        contrasts=[
            "O-Init minus K",
            "O-Dynamic minus K",
            "O-Full minus O-Init",
            "O-Full minus O-Dynamic",
            "O-Full - O-Init - O-Dynamic + K",
        ],
        admission="full block only, primary tasks first, then preselected independent repeat blocks, then eligible local pairs; no selection by score",
    )
    create(GEN / "cash.sqlite")
    freeze_file(PLAN, data)
    return data


def controls():
    p = prepare()

    def grade(item):
        iid, method = item
        f = GEN.parents[1] / "scores" / V / method / iid / "score.json"
        if not f.exists():
            if invoke(Path(__file__).name, "official", iid, method):
                return dict(
                    task=iid, method=method, resolved=None, receipt=str(f.relative_to(ROOT))
                )
        return dict(
            task=iid, method=method, resolved=read(f)["resolved"], receipt=str(f.relative_to(ROOT))
        )

    with ThreadPoolExecutor(3) as pool:
        rows = list(pool.map(grade, [(t, m) for t in p["pilot"] for m in ("gold", "empty")]))
    save(DEST / "environment-controls.json", dict(rows=rows, provider_calls=0))


if __name__ == "__main__":
    if sys.argv[1] == "prepare":
        prepare()
    elif sys.argv[1] == "controls":
        controls()
    elif sys.argv[1] == "official":
        from score_verified25 import score

        score(sys.argv[2], sys.argv[3], V, V, frozen_panel=PLAN)
