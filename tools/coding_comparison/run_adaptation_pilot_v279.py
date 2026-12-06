"""One original SWE-bench task per four-arm block, after the two frozen admission reviews."""

from concurrent.futures import ThreadPoolExecutor, as_completed
import fcntl
import json
from pathlib import Path
import subprocess
import sys
import time
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
from adaptation_campaign import (
    ART,
    PANEL,
    ROOT,
    RUN,
    account,
    digest,
    freeze,
    identity,
    read,
    rel,
    save,
)
import adaptation_runtime as stream
import grade_experience_panel_v275 as grader
import run_experience_panel_v275 as former
import validate_adaptation_decisions as choice
from proworksim.software_public_actions import public_action as action
from initial_budget_v266 import Meter, usage
from proworksim import software_adaptive_opening as opening
from proworksim import software_open_anomalies as ada
from proworksim.software_fixed_organization_clone_v131 import clone_function
from run_offline_scorer_v096 import launch_spec
from trace_adaptation_admission import VersionTrail
from qualify_adaptation_helpers_r2 import decorate as helper_feedback
from public_example_session import with_feedback
from qualify_adaptation_pilot_release import DEST, qualify

VERSION = "osa-adaptation-pilot-v279-r1"
GEN = RUN / "generation" / VERSION
ARMS = ("K", "OSA-I", "OSA-ID", "OSA-ID-E")
TEAM = 5_000_000


def packet(task):
    p = read(PANEL / "inputs" / (task + ".json"))
    return dict(
        p,
        candidate_member=dict(
            id=opening.C,
            active=False,
            eligible=True,
            conditions="distinct executable work, an accessible recipient, funded action and an exit condition",
        ),
    )


def protocol():
    f = DEST / "protocol.json"
    if f.exists():
        return read(f)
    engineering = qualify()
    if not engineering["admitted"]:
        raise ValueError("The original task-specific engineering requirements remain open")
    p = freeze()
    past = read(ART / "history/archives.json")
    costs = [r["outcome"]["nanoyuan"] for r in past.values() if r["batch"] == "osa-full25-v265"]
    # Historical cost plus 20 percent, rounded up to the next half yuan for each arm.
    estimate = (
        (6 * sum(costs) + 5 * len(costs) * 500_000_000 - 1) // (5 * len(costs) * 500_000_000)
    ) * 500_000_000
    material = [
        Path(__file__),
        Path(stream.__file__),
        Path(opening.__file__),
        Path(ada.__file__),
        Path(choice.__file__),
        Path(VersionTrail.snapshot.__code__.co_filename),
        Path(helper_feedback.__code__.co_filename),
        Path(with_feedback.__code__.co_filename),
        Path(stream.managed.__file__),
        Path(stream.managed.policy.__file__),
        ART / "ada/frozen.json",
        ART / "ada/sequence/frozen.json",
        ART / "decisions/results.json",
        ART / "libraries/topologies/freeze.json",
        PANEL / "intake.json",
        PANEL / "source-receipts.json",
        PANEL / "environment-controls.json",
        DEST / "engineering-review.json",
        ROOT / "tools/run_dynamic_panel_v248.py",
        ROOT / "tools/coding_comparison/qualify_adaptation_pilot_release.py",
        ROOT / "tools/coding_comparison/score_verified25.py",
        ROOT / "tools/coding_comparison/run_experience_panel_v275.py",
        ROOT / "tools/coding_comparison/run_osa_panel25_v265.py",
        ROOT / "src/proworksim/software_coordination_observer.py",
        ROOT / "src/proworksim/software_public_actions.py",
        ROOT / "src/proworksim/software_osa_events_v264.py",
        ROOT / "src/proworksim/software_assignment_contract.py",
        ROOT / "src/proworksim/software_repair_verification.py",
        ROOT / "src/proworksim/software_public_test_assignment.py",
        ART / "libraries/topologies/mapping.json",
        ART / "libraries/topologies/response.json",
    ]
    env = {r["task"]: r["admitted"] for r in read(PANEL / "environment-controls.json")["rows"]}
    blocks = []
    for t in p["v279"]["pilot"]:
        pk = packet(t)
        if not env[t] or not any(
            r["task"] == t and r["packet_hash"] == identity(read(PANEL / "inputs" / (t + ".json")))
            for r in read(PANEL / "source-receipts.json")
        ):
            raise ValueError("Panel/source qualification missing")
        blocks.append(
            dict(
                task=t,
                stratum=next(
                    x["stratum"]
                    for x in read(PANEL / "intake.json")["rows"]
                    if x["instance_id"] == t
                ),
                packet=identity(pk),
                baseline=identity(opening.fixed(pk)),
                arms=list(ARMS),
            )
        )
    rule = dict(
        arms=list(ARMS),
        blocks=blocks,
        team_tokens=TEAM,
        command_timeout="native full-task default; identical for all arms",
        registry={rel(x): digest(x) for x in material},
        libraries=choice.design()["libraries"],
        protected=p["protected_nanoyuan"],
        cash_ceiling=p["spending_ceiling"],
        ledger=p["opening_account"]["ledger"],
        estimate_per_arm=estimate,
        whole_block_escrow=estimate * 4,
        escrow_basis=dict(
            prior_tasks=len(costs),
            mean_yuan=sum(costs) / len(costs) / 1e9,
            margin=0.2,
            rounding_yuan=0.5,
        ),
        cash_rule="One active four-arm block. All four arms and both initial plans share its atomic aggregate envelope. Reserve from spendable funds, cap physical calls at this envelope; incomplete funding is censored. Release the unused part when all four are closed, then admit the next block in the prelisted order.",
        engineering_review=rel(DEST / "engineering-review.json"),
        decision_review=rel(ART / "decisions/results.json"),
        grade="Official evaluator on uniquely locked final tree and last legal delivery. Empty and absent legal endpoints reported separately. Same-content official code verdict may be used for the identical delivery.",
        differences={
            "K": "fixed opening, passive observation",
            "OSA-I": "shared generated opening, passive observation",
            "OSA-ID": "same unassisted opening as I, dynamic strategy, empty memory",
            "OSA-ID-E": "independent informed opening and dynamic strategy, frozen stage-relevant memories",
        },
        shared="I/ID share one literal saved plan, effective graph and logical opening debit. Both dynamic conditions have identical actions, model, private worker views, tools and contract. Only OSA reads historical cards. Freeze libraries during this batch. Passive ADA can suggest evaluation of new evidence in both dynamic arms.",
        endpoints=[
            "official_code",
            "official_delivery",
            "logical_and_physical_tokens",
            "cost_per_success",
            "changes",
            "new_product",
            "adoption",
            "validated",
            "anomaly_opportunities",
            "confirmed_new_pattern",
        ],
        uncertainty="Four selected development tasks. Missing/failed execution, cash-limited and unknown results stay on the planned denominators.",
    )
    old_path = ART / "pilot/protocol.json"
    old = read(old_path)
    unchanged = (
        "blocks",
        "arms",
        "team_tokens",
        "command_timeout",
        "libraries",
        "protected",
        "cash_ceiling",
        "ledger",
        "estimate_per_arm",
        "whole_block_escrow",
        "cash_rule",
        "endpoints",
    )
    if any(rule[k] != old[k] for k in unchanged):
        raise ValueError("Preselected panel, comparison or funding contract changed")
    overlap = {}
    for s in ("protocol.json", "r3/protocol.json", "final/protocol.json"):
        a = read(ROOT / "artifacts/osa-coordination-observer-v277-2" / s)
        ids = {v["task"] for v in a["fresh"] + a["historical"]}
        overlap[s] = [b["task"] for b in blocks if b["task"] in ids]
    rule.update(
        revision=VERSION,
        previous_protocol=rel(old_path),
        previous_sha256=digest(old_path),
        observer_review_task_overlap=overlap,
        common_source="Same repaired worker harness, refusal observer, private scoring and frozen libraries in this batch. No card or detector update from pilot outcomes.",
    )
    save(f, rule)
    return rule


def gate_state():
    p = protocol()
    eng = ROOT / p["engineering_review"]
    verdict = read(eng) if eng.is_file() else {}
    decision = read(ROOT / p["decision_review"])
    funds = account()
    return dict(
        engineering=verdict.get("admitted", False),
        decisions=decision["decision_feasibility_gate"],
        settled=funds["paid"],
        pending=funds["pending"],
        spendable=p["cash_ceiling"] - funds["paid"] - funds["pending"],
        escrow=p["whole_block_escrow"],
    )


def opening_choices(row, p, block):
    t = row["instance_id"]
    pk = packet(t)
    root = GEN / "openings" / t
    entries = {"K": dict(graph=opening.fixed(pk), status="fixed", tokens=0, charged=0, shown=[])}
    for label, arm in [("shared", "A"), ("informed", "B")]:
        f = root / (label + ".json")
        lane = VERSION + "-opening-" + label
        if not f.exists():
            cards = choice.retrieval("opening", arm, pk, choice.libs())
            client = choice.DecisionClient(root / label, row, lane, 100000, block["cap"])
            result = choice.opening_decision(pk, cards, client.ask)
            bill = usage(t, lane, path=ROOT / p["ledger"]).get("settled", {})
            save(
                f,
                dict(
                    graph=result["plan"],
                    status=result["status"],
                    tokens=bill["tokens"],
                    charged=bill["nanoyuan"],
                    shown=[x["id"] for x in cards],
                    raw=result,
                ),
            )
        entry = read(f)
        for k in ("OSA-I", "OSA-ID") if label == "shared" else ("OSA-ID-E",):
            entries[k] = entry
    if identity(entries["OSA-I"]) != identity(entries["OSA-ID"]):
        raise ValueError("Paired opening did not match")
    save(
        root / "bindings.json",
        {
            k: dict(
                hash=identity(v["graph"]),
                tokens=v["tokens"],
                physical_charge=v["charged"] if k != "OSA-ID" else 0,
                logical_charge=v["charged"],
            )
            for k, v in entries.items()
        },
    )
    return entries


def worker_view(packet, plan, who, version):
    packages = []
    for q in plan["packages"]:
        duties = [x["role"] for x in q["support"] if x["member"] == who]
        for name, role in (
            (
                "owner",
                "produce the named work product"
                if plan.get("contract") == opening.EXECUTION_CONTRACT
                else "implement",
            ),
            ("integrator", "integrate"),
            ("reviewer", "verify"),
        ):
            if q[name] == who:
                duties.append(role)
        if q.get("recipient") == who and q["owner"] != who:
            duties.append("receive product")
        if duties:
            packages.append(
                dict(
                    id=q["id"],
                    owner=q["owner"],
                    duties=duties,
                    scope=q["scope"],
                    **(
                        {k: q[k] for k in ("requirement_refs", "recipient")}
                        if "requirement_refs" in q
                        else {}
                    ),
                    **(
                        {
                            "closure": {
                                "required_for_delivery": True,
                                "closed_by": q["owner"],
                                "signer": plan["final_signer"],
                                "version": "Current package version; publish authored work, or bind evidence to the exact tested version.",
                                "if_reopened": "Completion and dependent verification may need renewal.",
                            }
                        }
                        if plan.get("contract") == opening.EXECUTION_CONTRACT
                        else {}
                    ),
                    product=q["product"],
                    check=q["verify_behavior"],
                )
            )
    by_id = {q["id"]: q for q in plan["packages"]}
    handoffs = []
    for e in plan["relations"]:
        if e["kind"] in opening.HANDOFF_KINDS:
            upstream, downstream = by_id[e["upstream"]], by_id[e["downstream"]]
            if who in (upstream["owner"], downstream["owner"]):
                handoffs.append(
                    dict(
                        product=upstream["product"],
                        producer=upstream["owner"],
                        receiver=downstream["owner"],
                        downstream=downstream["id"],
                        needed_by=e["kind"].removeprefix("handoff_before_"),
                        may_prepare_now=True,
                    )
                )
    return dict(
        **({"product_handoffs": handoffs} if handoffs else {}),
        member=who,
        organization_version=version,
        active_members=plan["members"],
        own_packages=packages,
        public_requirements=packet["obligations"],
        public_paths=[c["path"] for c in packet["code"]],
        dependencies=plan["relations"],
        final_signer=plan["final_signer"],
    )


def native_observer(trail, pk, seed, arm, known):
    parent = helper_feedback(with_feedback(stream.managed.Observer, design=True), None)

    class Pilot(parent):
        def attach(self, w, rt, row, out, signals, public_task):
            if (pk["task"], pk["issue"], pk["base_commit"]) != (
                public_task["instance_id"],
                public_task["problem_statement"],
                public_task["base_commit"],
            ):
                raise ValueError("Wrong opening identity")
            super().attach(w, rt, row, out, signals, public_task)
            w.freeze_worker_graph()
            trail.world, trail.rt = w, rt
            cut = len(w.state["software_events"])
            save(
                out / "trajectory-start.json",
                dict(cut=cut, organization_version=w.control()["version"]),
            )
            trail.snapshot(w, rt.opportunities, "before_opening")
            r = opening.activate(w, rt, pk, seed["graph"])
            with w.store.lock():
                w.state = w.store.load()
                w.audit_state()["opening_file_hints"] = [c["path"] for c in pk["code"]]
                w.store.save(w.state)
            for m in rt.labels:
                conv = rt.policies[m].conversation
                conv.send_message(
                    json.dumps(
                        worker_view(pk, seed["graph"], m, r["after"]["version"]), ensure_ascii=False
                    )
                )
            save(
                out / "opening-contract.json",
                dict(
                    plan=identity(seed["graph"]),
                    opening=seed["status"],
                    logical_tokens=seed["tokens"],
                    receipt=r,
                ),
            )
            self.events = []
            self.announced = set()
            self.native_out = out

        def observe(self, o, facts):
            result = super().observe(o, facts)
            e = action(o, self.rt.opportunities)
            self.events.append(e)
            self.events = self.events[-8:]
            hits = ada.actionable_seeds(self.events)
            for h in known:
                hits.extend((h["key"], s) for s in ada.matches(h["pattern"], self.events))
            report = []
            for tag, ids in hits:
                k = identity([tag, ids])
                if k in self.announced:
                    continue
                self.announced.add(k)
                report.append(
                    dict(
                        id=k,
                        pattern=tag,
                        observed=ids,
                        step=self.rt.opportunities,
                        member=e["actor"],
                        status="candidate",
                        version=e.get("version"),
                        source="public action sequence",
                    )
                )
            if report:
                stream.append(self.native_out / "ada-candidates.jsonl", dict(findings=report))
                trail.ada_candidates.extend(report)
                if (
                    not result
                    and arm in ("OSA-ID", "OSA-ID-E")
                    and not self.w.protocol()["terminal"]
                ):
                    f = report[-1]
                    result = self.fold(
                        dict(
                            type="verification",
                            id=f["id"],
                            step=f["step"],
                            member=f["member"],
                            reason="Review the public event pattern "
                            + f["pattern"]
                            + " and its scope.",
                        )
                    )
            return result

    return stream.observed(Pilot, trail)


def branch(t, arm):
    p = protocol()
    g = gate_state()
    if arm not in ARMS or not g["engineering"] or not g["decisions"]:
        raise ValueError("Unadmitted pilot")
    block = read(GEN / "blocks" / (t + ".json"))
    row = next(r for r in read(PANEL / "intake.json")["rows"] if r["instance_id"] == t)
    root = GEN / arm / t
    root.mkdir(parents=True, exist_ok=True)
    f = root / "generation-status.json"
    with (root / "attempt.lock").open("a") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if f.exists():
            return
        if (root / "started.json").exists():
            raise ValueError("Prior paid identity requires reconciliation")
        pk = packet(t)
        saved = GEN / "openings" / t
        seed = (
            dict(graph=opening.fixed(pk), status="fixed", tokens=0, charged=0)
            if arm == "K"
            else read(saved / ("informed.json" if arm == "OSA-ID-E" else "shared.json"))
        )
        if read(saved / "bindings.json")[arm]["hash"] != identity(seed["graph"]):
            raise ValueError("Opening changed")
        stores = choice.libs()
        limit = p["team_tokens"] - seed["tokens"]
        trail = VersionTrail(root / "episode")
        trail.ada_candidates = []
        fn, _ = stream.runtime_generate(trail, team_tokens=limit)
        glob = fn.__globals__
        policy = glob["policy"]
        lane = VERSION + "-" + arm
        db = ROOT / p["ledger"]

        def assess(state, ask):
            cards = choice.retrieval("dynamic", "D" if arm == "OSA-ID-E" else "A", state, stores)

            def send(wire, phase):
                value = choice.add_memories(wire, cards)
                payload = json.loads(value["messages"][-1]["content"])
                payload["public_anomaly_candidates"] = trail.ada_candidates[-3:]
                value["messages"][-1]["content"] = json.dumps(
                    payload, ensure_ascii=False, separators=(",", ":")
                )
                return ask(value, phase)

            d, trace = policy.assess(state, send)
            stream.append(
                root / "experience.jsonl",
                dict(
                    key=state["decision_key"],
                    shown=[c["id"] for c in cards],
                    choice=d.get("choice"),
                ),
            )
            return d, trace

        run = clone_function(
            fn, {**glob, "policy": SimpleNamespace(**{**vars(policy), "assess": assess})}
        )
        known = read(ART / "ada/frozen.json")["eligible"]
        save(
            root / "started.json",
            dict(start=time.time(), task=t, arm=arm, opening=identity(seed["graph"])),
        )
        rec = dict(
            task=t,
            arm=arm,
            episode=rel(root / "episode"),
            status="technical_unknown",
            shared_opening=arm in ("OSA-I", "OSA-ID"),
            opening_tokens=seed["tokens"],
        )
        try:
            run(
                row,
                root / "episode",
                Meter(row, lane, limit, path=db, cash_limit=block["cap"], version=VERSION),
                dynamic=arm in ("OSA-ID", "OSA-ID-E"),
                mode="O2" if arm in ("OSA-ID", "OSA-ID-E") else "K",
                observer_type=native_observer(trail, pk, seed, arm, known),
            )
            r = read(root / "episode/result.json")
            rec.update(status=r["status"], termination=r.get("termination"), error=r.get("error"))
        except Exception as exc:
            rec["error"] = str(exc)[:500]
        meter = usage(t, lane, path=db)
        rec.update(
            worker_and_strategy_usage=meter,
            logical_tokens=seed["tokens"] + meter.get("settled", {}).get("tokens", 0),
        )
        save(f, rec)


def score(t, a):
    scoring = clone_function(
        grader.grade, {**vars(grader), "GEN": GEN, "VERSION": VERSION, "__file__": __file__}
    )
    clone_function(former.score_branch, {**vars(former), "GEN": GEN, "grade": scoring})(t, a)


def coordinator():
    p = protocol()
    GEN.mkdir(parents=True, exist_ok=True)
    (GEN / "scratch").mkdir(exist_ok=True)
    g = gate_state()
    if not g["engineering"] or not g["decisions"]:
        save(
            DEST / "admission.json",
            dict(
                planned=16, launched=0, state="awaiting_engineering_or_decision_qualification", **g
            ),
        )
        return
    if any(digest(ROOT / k) != v for k, v in p["registry"].items()):
        raise ValueError("Pilot implementation changed after freeze")

    def invoke(t, a):
        cmd, env = launch_spec([str(Path(__file__).resolve()), "worker", t, a])
        env["TMPDIR"] = str(GEN / "scratch")
        with (GEN / (a + "-" + t + ".log")).open("ab") as log:
            return subprocess.run(cmd, env=env, stdout=log, stderr=log).returncode

    with (GEN / "coordinator.lock").open("a") as owned, ThreadPoolExecutor(2) as grades:
        fcntl.flock(owned, fcntl.LOCK_EX | fcntl.LOCK_NB)
        history = []
        scores = []
        for b in p["blocks"]:
            t = b["task"]
            f = GEN / "blocks" / (t + ".json")
            g = gate_state()
            if not f.exists():
                if g["pending"] or g["spendable"] < g["escrow"]:
                    history.append(dict(task=t, status="budget_not_admitted", **g))
                    break
                save(
                    f,
                    dict(
                        task=t,
                        cap=g["settled"] + g["escrow"],
                        start_paid=g["settled"],
                        escrow=g["escrow"],
                        packet=b["packet"],
                    ),
                )
            row = next(r for r in read(PANEL / "intake.json")["rows"] if r["instance_id"] == t)
            try:
                opening_choices(row, p, read(f))
            except Exception as e:
                history.append(
                    dict(task=t, status="opening_technical_unknown", reason=repr(e)[:300])
                )
                continue
            with ThreadPoolExecutor(4) as gen:
                futures = {gen.submit(invoke, t, a): a for a in ARMS}
                for fut in as_completed(futures):
                    a = futures[fut]
                    try:
                        code = fut.result()
                        if code == 0:
                            scores.append((t, a, grades.submit(score, t, a)))
                        history.append(dict(task=t, arm=a, process_exit=code))
                    except Exception as e:
                        history.append(dict(task=t, arm=a, error=repr(e)[:220]))
            save(DEST / "queue.json", history)
        for t, a, sc in scores:
            try:
                sc.result()
            except Exception as e:
                history.append(dict(task=t, arm=a, grade_error=repr(e)[:220]))
        save(DEST / "queue.json", history)
        launched = sum(
            (GEN / a / b["task"] / "started.json").is_file() for a in ARMS for b in p["blocks"]
        )
        save(
            DEST / "admission.json",
            dict(
                planned=16,
                launched=launched,
                state="dispatch_closed",
                history=history,
                **gate_state(),
            ),
        )


if __name__ == "__main__":
    if sys.argv[1:] == ["freeze"]:
        protocol()
    elif sys.argv[1:] == ["run"]:
        coordinator()
    elif sys.argv[1:2] == ["worker"]:
        branch(*sys.argv[2:])
    elif sys.argv[1:2] == ["one"]:
        from score_verified25 import score as official

        official(sys.argv[2], sys.argv[3], VERSION, VERSION, frozen_panel=PANEL / "intake.json")
