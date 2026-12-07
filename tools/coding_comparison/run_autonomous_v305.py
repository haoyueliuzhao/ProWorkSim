"""No-memory organization development panel. Admit whole S/K/F0 blocks on a separate ledger."""

import fcntl
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_team_value_v303 as team
from prepare_initial_panel_v266 import source_packet
from initial_budget_v266 import create
from organization_pilot_v294 import FB, packet as public_packet

old, pilot = team.old, team.pilot
V = "osa-autonomous-v305"
DEST = old.DEST.with_name(V)
GEN = old.GEN.with_name(V)
PLAN = DEST / "protocol.json"
ARMS = ("S", "K", "F0")
TASKS = (
    "pytest-dev__pytest-10356",
    "django__django-14089",
    "fb-1de3a5da74cf0620",
    "astropy__astropy-13453",
    "astropy__astropy-13579",
    "fb-3e3031a9f575d7b1",
)
QUOTES = ("markers", "__reversed__", None, "formats", "world_to_pixel", None)
STRATA = ("complex", "focused", "feature", "focused", "complex", "feature")
OPEN = """You are the team's independent organization strategist. Read the public issue, source, test entry and available resources. Identify the engineering outcomes the user needs. Compare a simple single-owner path with work that can run independently and supply different information or usable code. Choose an economical organization. A second worker can independently trace a user entry, examine a competing explanation, check existing behavior, or implement a distinct component. Use a reviewer only when there is a distinct question to answer. Give each active member a concrete product, its recipient and an opportunity to act. Permit independent exploration before sharing hypotheses. Split by deliverable rather than file count. Account for every requirement exactly once; supporting packages may cite shared requirements. For each handoff, check that the upstream recipient equals the downstream owner, and identify the exact candidate or evidence they can access. Require waiting only for a confirmed dependency. Reserve time for adoption, integration and submission by member_001. Use only the executable roster and schema offered. Self-check the complete graph once; return the requested tool action."""
MID = """Before choosing, inspect the current project facts, work obligations, organization graph, remaining resources and actual products. Ask what engineering capability is missing and whether current owners can supply it. Consider new independent work even without an incident. A failed check alone does not justify more members. Compare keeping the arrangement with a feasible combination of D0 membership, D1 duty, D2 work ownership, D3 collaboration, D4 dependencies, D5 verification, D6 integration and D7 scheduled opportunity. Select only offered operations. Identify the additional product, how it will differ from existing work, who can use it and when the team can act on it. Allow independent hypotheses; keep communication open. Consider integration effort and remaining time. Reevaluate on concrete evidence. KEEP or abstain when change has no clear incremental value. Use the existing tool contract without extra reports."""
call = old.bind(old.call, GEN=GEN, __file__=__file__)


WORKER = (
    "At the start of your own work, use the public issue and repository to decide which "
    "behavior, technical explanation or implementation scope you can establish. For complementary "
    "work, form a check or hypothesis before adopting your partner's explanation. Share useful "
    "evidence early, with its candidate version and intended recipient. Communicate normally. "
    "Use the simplest sufficient path; no additional memo, review or approval is required."
)


def worker_view(raw, actor, role, version, history, world, runtime):
    shown, meta = team.shared.worker_view(raw, actor, role, version, history, world, runtime)
    if role == "worker":
        shown["messages"][0]["content"] += "\n" + WORKER
        meta["shown_wire"] = old.identity(shown)
    return shown, meta


class TeamExecution(team.shared.Execution):
    __init__ = old.bind(team.shared.Execution.__init__, worker_view=worker_view)


team_workflow = SimpleNamespace(**{**vars(team.shared), "Execution": TeamExecution})


def opening(root, row, arm, pk, account, bank):
    if arm != "F0":
        return team.opening(root, row, arm, pk, account, [])
    decision = old.bind(pilot.former.choice.opening_decision, OPEN=OPEN)
    choice = SimpleNamespace(**{**vars(pilot.former.choice), "opening_decision": decision})
    former = SimpleNamespace(**{**vars(pilot.former), "choice": choice})
    return old.bind(pilot.opening_seed, V=V, former=former)(root, row, arm, pk, account, [])


def mid(wire, phase, state, ask, log):
    wire["messages"][0]["content"] += "\n" + MID
    return pilot.disposition_wire(wire, phase, state, ask, log)


def prepare():
    if PLAN.exists():
        return
    configs = {}
    for f in (old.ROOT / "runs/software-benchmark-v064/full-verified-r1/configs").glob("*.json"):
        c = old.read(f)
        if c["group_id"] == "DEEPSEEK_PROJECT_B5000K" and c["instance_id"] in TASKS:
            configs[c["instance_id"]] = (f, c)
    fb = {r["instance_id"]: r for r in old.read(FB / "protocol.json")["rows"]}
    GEN.mkdir(parents=True, exist_ok=True)
    rows = []
    for idx, (iid, quote, stratum) in enumerate(zip(TASKS, QUOTES, STRATA)):
        if iid in fb:
            row = dict(fb[iid], benchmark="FeatureBench")
            pk = public_packet(row)
        else:
            f, c = configs[iid]
            task = c["public_task"]
            issue = task["problem_statement"]
            assert (
                quote in issue
                and c["public_test_entry"]["admitted"]
                and not c["hidden_material_in_actor_payload"]
            )
            m = old.read(c["scorer_request_base"]["baseline_mapping"]["path"])
            assert m["actor_tree_equals_official_tree"] and task["base_commit"] == m["dataset_base"]
            line = next(l.strip() for l in issue.splitlines()[1:] if quote in l and l.strip())
            row = dict(
                index=idx + 100,
                instance_id=iid,
                repo=task["repo"],
                benchmark="Verified",
                base_commit=task["base_commit"],
                image_name=c["scorer_request_base"]["image"]["image_id"],
                configuration=dict(path=str(f), bytes=f.stat().st_size, sha256=old.digest(f)),
                actor_image=m["actor_image_id"],
                actor_head=m["actor_head"],
                base_tree=m["actor_tree"],
                requirements=[
                    dict(id="R1", exact_public_quote=issue.splitlines()[0].strip()),
                    dict(id="R2", exact_public_quote=line),
                ],
            )
            source_packet(
                row, generation=GEN, artifacts=GEN, container_label="proworksim.v305.intake"
            )
            pk = old.read(GEN / "inputs" / (iid + ".json"))
        pk["candidate_member"] = {
            **pk["candidate_member"],
            "eligible": False,
            "conditions": "Two workers start; a third can join later.",
        }
        pilot.opening.compile_plan(pk, pilot.opening.fixed(pk))
        old.freeze_file(DEST / "inputs" / (iid + ".json"), pk)
        rows.append(dict(row, exposure="one", stratum=stratum, input_sha256=old.identity(pk)))
    create(GEN / "cash.sqlite")
    old.freeze_file(
        PLAN,
        dict(
            pilot=list(TASKS),
            rows=rows,
            arms=list(ARMS),
            ledger=str((GEN / "cash.sqlite").relative_to(old.ROOT)),
            cash_ceiling=200_000_000_000,
            team_tokens=5000000,
            reserve=120_000_000_000,
            experience=False,
            training=False,
            prompts=dict(opening=OPEN, midtask=MID, worker=WORKER),
            primary="official resolved; compare F0-S and F0-K by benchmark",
        ),
    )


def main():
    cmd, *args = sys.argv[1:]
    if cmd == "prepare":
        return prepare()
    p = old.read(PLAN)
    row_for = lambda i: next(r for r in p["rows"] if r["instance_id"] == i)

    def packet(r):
        pk = old.read(DEST / "inputs" / (r["instance_id"] + ".json"))
        assert old.identity(pk) == r["input_sha256"]
        return pk

    if cmd == "go":
        assert p["prompts"] == dict(opening=OPEN, midtask=MID, worker=WORKER)
        with (GEN / "queue.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            q = []
            for iid in TASKS:
                with ThreadPoolExecutor(2) as pool:
                    list(pool.map(lambda m: call("official", iid, m), ("gold", "empty")))
                suffix = (
                    "transport-r2/score.json"
                    if row_for(iid)["benchmark"] == "FeatureBench"
                    else "score.json"
                )
                results = [
                    GEN.parents[1] / "scores" / V / m / iid / suffix for m in ("gold", "empty")
                ]
                ok = all(
                    f.exists() and old.read(f)["resolved"] is v
                    for f, v in zip(results, (True, False))
                )
                out = (
                    old.bind(old.block, GEN=GEN, PLAN=PLAN, call=call)(
                        iid, ARMS, "blocks", p["reserve"]
                    )
                    if ok
                    else dict(status="environment_not_admitted")
                )
                q.append(dict(task=iid, controls=ok, **out))
                old.save(DEST / "queue.json", q)
        return
    iid, arm = args
    assert iid in TASKS and arm.removesuffix("-delivery") in (*ARMS, "gold", "empty")
    if cmd == "worker" and arm in ARMS:
        old.bind(
            pilot.branch,
            GEN=GEN,
            V=V,
            ARMS=ARMS,
            freeze=lambda: p,
            row_for=row_for,
            disposition_wire=mid,
            opening_seed=opening,
            eligible_opening=packet,
            make_observer=team.observer,
        )(
            iid,
            arm,
            workflow_module=team.single if arm == "S" else team_workflow,
            experience=False,
            dynamic_override=arm == "F0",
        )
    elif cmd == "official":
        if row_for(iid)["benchmark"] == "FeatureBench":
            if pilot.fb_score(iid, arm, V):
                raise RuntimeError("Official FeatureBench scoring failed")
        elif not (GEN.parents[1] / "scores" / V / arm / iid / "score.json").exists():
            from score_verified25 import score

            score(iid, arm, V, V, frozen_panel=PLAN)
    elif cmd == "score":
        old.bind(
            pilot.score,
            GEN=GEN,
            V=V,
            row_for=row_for,
            invoke=call,
            fb_score=lambda i, m: pilot.fb_score(i, m, V),
        )(iid, arm)
    else:
        raise ValueError(cmd)


if __name__ == "__main__":
    main()
