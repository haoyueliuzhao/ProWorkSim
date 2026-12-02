"""Score the decision quality of at most one new real site per missing stratum, without replaying its suffix."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_react_access_v264_1 as batch
import recover_access_watch_v264_1 as watch
from report_access_v264_1 import software_events
from proworksim.software_public_test_history import root_pytest_nodes

ART = batch.ART / "rare-decisions"
V = "osa-access-rare-decisions-v264-1"
OUT = batch.cash.RUN / "generation" / V
LIMIT = 120_000


def corroborate(cut, cp):
    t = cut["trigger"]
    events = software_events(cp / "world/control/state.json")
    if t["type"] == "regression":
        target = t["target"]
        matched = []
        for e in events:
            if e.get("actor_id") != t["member"] or e.get("kind") != "test" or not e.get("executed"):
                continue
            ref = e.get("source_reference") or {}
            if ref not in (t["previous"]["source"], t["source"]):
                continue
            if isinstance(target, str):
                status = root_pytest_nodes(e).get(target)
                if status is None:
                    continue
            else:
                ex = (e.get("public_execution") or {}).get("execution") or {}
                if (
                    e.get("public_test_selection") != target
                    or not ex.get("command_executed")
                    or not (ex.get("counts") or {}).get("tests_run")
                ):
                    continue
                status = "passed" if e["passed"] else "failed"
            matched.append(
                dict(sequence=e["sequence"], command=e["operation_id"], source=ref, status=status)
            )
        old = next(
            (
                r
                for r in reversed(matched)
                if r["command"] == t["previous"]["command"] and r["status"] == "passed"
            ),
            None,
        )
        current = next(
            (
                r
                for r in reversed(matched)
                if r["command"] == t["command"] and r["status"] == "failed"
            ),
            None,
        )
        if (
            not old
            or not current
            or old["sequence"] >= current["sequence"]
            or old["source"] == current["source"]
        ):
            return None
        return dict(
            kind="same_named_node" if isinstance(target, str) else "same_public_selection",
            target=target,
            prior=old,
            current=current,
        )
    # Dependency and merge reports have to retain the actual blocked command or a positive conflict count.
    if t["type"] == "dependency" and any(
        str(g.get("kind", "")).startswith("upstream_") for g in t.get("gaps", [])
    ):
        return dict(kind="blocked_command", command=t["command"], package=t["task"], gaps=t["gaps"])
    if t["type"] == "integration" and t.get("conflicts"):
        return dict(
            kind="observed_merge_conflict",
            command=t["command"],
            patch=t.get("patch"),
            conflicts=t["conflicts"],
        )
    return None


def freeze():
    path = ART / "protocol.json"
    assert not path.exists()
    p = batch.read(batch.PLAN)
    cases = {c["task"]: c for c in p["cases"]}
    found = [
        (f.parents[3].name, f.parents[2].name, f)
        for f in batch.OUT.glob("*/*/future-sites/*/eligibility.json")
    ]
    if (watch.OUT / watch.TASK / "found/eligibility.json").is_file():
        found.append((watch.TASK, "WATCH", watch.OUT / watch.TASK / "found/eligibility.json"))
    order = {"WATCH": 0, "K": 1, "O1": 2, "O2": 3}
    sites = []
    audit = []
    occupied = set()
    for task, arm, f in sorted(found, key=lambda x: (order[x[1]], x[0], str(x[2]))):
        cut = batch.read(f)
        cp = f.parent / "checkpoint"
        typ = cut["trigger"]["type"]
        category = "dependency" if typ == "dependency" else "conflict_or_regression"
        proof = corroborate(cut, cp)
        audit.append(
            dict(
                task=task,
                arm=arm,
                type=typ,
                source=str(f.relative_to(batch.ROOT)),
                proven=bool(proof),
                eligible_resource=batch.TEAM - cut["logical_prefix"] >= batch.MIN_AFTER_CUT,
            )
        )
        if (
            not proof
            or category in occupied
            or task in {c["task"] for c in sites}
            or not audit[-1]["eligible_resource"]
        ):
            continue
        occupied.add(category)
        sites.append(
            dict(
                task=task,
                arm=arm,
                cut=cut,
                category=category,
                source=str(cp.relative_to(batch.ROOT)),
                identity=batch.read(cp / "manifest.json")["identity"],
                proof=proof,
                billing_index=cases[task]["billing_index"],
            )
        )
    batch.save(
        path,
        dict(
            version=V,
            sites=sites,
            inventory=audit,
            parent=batch.file_hash(batch.PLAN),
            code=batch.file_hash(Path(__file__)),
            mode="Within-development independent public state review plus OSA decision only. No activation, worker replay, or grade. Prefer a neutral watch or fixed-team branch; no suffix, prediction or grader state enters the review. At most one distinct task per missing stratum. Reserve sufficient funds for an entire potential matched trio plus this review before sending a request; release the unused hold.",
        ),
    )
    print([(s["task"], s["category"]) for s in sites], flush=True)


def run():
    plan = batch.read(ART / "protocol.json")
    assert plan["code"] == batch.file_hash(Path(__file__)) and not (ART / "outcomes.json").exists()
    original = {c["task"]: c for c in batch.read(batch.PLAN)["cases"]}
    rows = []
    for s in plan["sites"]:
        task = s["task"]
        c = original[task]
        cp = batch.ROOT / s["source"]
        remaining = batch.TEAM - s["cut"]["logical_prefix"]
        reserve = batch.clone_function(
            batch.cash.admit_block, {**vars(batch.cash), "LIMIT": remaining + (LIMIT + 2) // 3}
        )
        result = dict(task=task, category=s["category"], identity=s["identity"], activated=False)
        if not reserve(task, arms=3, version=V, cap=batch.CAP):
            rows.append(dict(**result, status="whole_block_budget_unavailable"))
            continue
        meter = None
        try:
            project = batch.clone_function(
                batch.panel.screen.public_checkpoint,
                {
                    **vars(batch.panel.screen),
                    "OUT": OUT / "projection",
                    "bank": lambda *_: (c["task_row"], c["bank"]),
                },
            )
            state, _, _ = project(cp, task, s["cut"]["trigger"])
            state["resources"]["available_tokens"] = remaining
            meter = batch.panel.MeteredCalls(task, s["billing_index"], V, LIMIT, OUT / task)
            spec = batch.panel.reviewer(state)["tools"][0]["function"]["parameters"]
            req = batch.policy.initial.request(batch.panel.CHECK, batch.policy.packet(state), spec)
            decision = batch.policy.initial.parse(meter.ask(req, "independent_review"))
            batch.Draft202012Validator(spec).validate(decision)
            result.update(
                independent_review=decision,
                public_packet_sha256=batch.panel.screen.digest(batch.policy.packet(state)),
            )
            if decision["verdict"] == "insufficient" or (
                decision["verdict"] == "eligible" and not decision["alternatives"]
            ):
                result["status"] = "not_admitted_by_review"
            else:
                choice, phases = batch.policy.assess(state, meter.ask)
                batch.policy.compile_choice(state, choice)
                result.update(
                    status="decision_checked",
                    selection=choice,
                    phases=phases,
                    controller_abstention=any(
                        r["phase"] == "controller_abstention" for r in phases
                    ),
                )
        except Exception as e:
            result.update(status="technical_unknown", error=type(e).__name__ + ": " + str(e))
        finally:
            if meter:
                result["physical_tokens"] = meter.spent
            with batch.cash.db() as db:
                db.execute(
                    "update calls set status='released',amount=0 where id=? and status='block_hold'",
                    (batch.cash.hold(task, V),),
                )
        rows.append(result)
        batch.save(ART / "decisions" / (task + ".json"), result)
    batch.save(ART / "outcomes.json", rows)
    print([(r["task"], r["status"]) for r in rows], flush=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["freeze"]:
        freeze()
    elif sys.argv[1:] == ["run"]:
        run()
    else:
        raise SystemExit("freeze | run")
