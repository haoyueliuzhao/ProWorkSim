"""Run prospectively registered complete task triples; only task-scoped physical calls are billed."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from copy import deepcopy
import fcntl
import json
from pathlib import Path
import subprocess
import sys
import time
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
from organization_pilot_v294 import (
    eligible_opening,
    ARMS,
    BANK,
    DEST,
    GEN,
    ROOT,
    TEAM,
    V,
    VER,
    digest,
    freeze,
    freeze_file,
    identity,
    opening,
    read,
    save,
)
from organization_experience_v296 import cards, cases
from initial_budget_v266 import Meter, db, usage
import run_adaptation_pilot_v279 as former
from featurebench_prefix_actor_v292 import FeatureBenchActor, FBPY
from run_offline_scorer_v096 import launch_spec
from proworksim.software_osa_decision_v263 import request
from proworksim.software_fixed_organization_clone_v131 import clone_function
from proworksim.software_sdk_resume_v203_3_4 import save as checkpoint_save
from trace_adaptation_admission import VersionTrail


def row_for(iid):
    return next(r for r in freeze()["rows"] if r["instance_id"] == iid)


def select_cards(mode, options, ask, phase, tool, context):
    if len(options) < 2 or mode != "on_request":
        return options[: 1 if mode == "one" else 2], None
    wire = request(
        "You are the organization strategist. Does this first experience leave a specific information gap worth reading another card? Return a boolean and the gap. This call grants no permissions.",
        dict(first=options[0], phase=phase, context=context),
        {
            "type": "object",
            "properties": {"request_second": {"type": "boolean"}, "reason": {"type": "string"}},
            "required": ["request_second", "reason"],
            "additionalProperties": False,
        },
        tool,
    )
    wire["max_tokens"] = 160
    body = ask(wire, "card_read")
    try:
        (call,) = body["choices"][0]["message"]["tool_calls"]
        parsed = json.loads(call["function"]["arguments"])
        if (
            call["function"]["name"] != tool
            or type(parsed["request_second"]) != bool
            or not parsed["reason"]
        ):
            raise ValueError("Invalid card read")
    except (ValueError, KeyError, TypeError):
        parsed = dict(request_second=False, reason="No valid second-card request", invalid=True)
    return (options if parsed["request_second"] else options[:1]), parsed


def opening_seed(root, row, arm, pk, account, bank):
    if arm == "K":
        return dict(status="fixed", graph=opening.fixed(pk), tokens=0)
    lane = f"{V}-{arm}-opening"
    client = former.choice.DecisionClient.__new__(former.choice.DecisionClient)
    client.folder = root / "opening-api"
    client.folder.mkdir(exist_ok=True)
    client.arm = lane
    client.row = row
    client.ledger = ROOT / account["ledger"]
    client.meter = Meter(
        row, lane, 100000, path=client.ledger, cash_limit=account["cash_ceiling"], version=V
    )
    options = cards(bank, "opening", pk, pk["repo"]) if arm == "OE" else []
    shown, readout = select_cards(
        row["exposure"],
        options,
        client.ask,
        "opening",
        "submit_initial_graph",
        dict(issue=pk["issue"], obligations=pk["obligations"]),
    )
    result = former.choice.opening_decision(pk, shown, client.ask)
    used = usage(pk["task"], lane, path=client.ledger).get("settled", {}).get("tokens", 0)
    save(
        root / "opening.json",
        dict(
            graph=result["plan"],
            status=result["status"],
            tokens=used,
            readout=readout,
            shown=shown,
            raw=result,
        ),
    )
    return dict(status=result["status"], graph=result["plan"], tokens=used)


def disposition_wire(wire, phase, state, ask, log):
    """Offer explicit deferral or one metered read of additional public receipts."""
    params = wire["tools"][0]["function"]["parameters"].get("properties", {}).get("choice", {})
    menu = params.get("enum", [])
    if "ABSTAIN" not in menu:
        return ask(wire, phase)
    menu.extend(["GATHER_EVIDENCE", "DEFER"])
    for clause in wire["tools"][0]["function"]["parameters"].get("allOf", []):
        neutral = clause.get("if", {}).get("properties", {}).get("choice", {}).get("enum", [])
        if "ABSTAIN" in neutral:
            neutral.extend(["GATHER_EVIDENCE", "DEFER"])
    wire["messages"][0]["content"] += (
        " DEFER preserves the graph until the stated reevaluation condition. GATHER_EVIDENCE requests one expanded read of public receipts before this decision. Use the same other fields as for ABSTAIN."
    )

    def choice(body):
        calls = body["choices"][0]["message"].get("tool_calls") or []
        if len(calls) != 1:
            return None, None
        try:
            return calls[0]["function"], json.loads(calls[0]["function"]["arguments"])
        except (ValueError, KeyError):
            return None, None

    body = deepcopy(ask(wire, phase))
    fn, value = choice(body)
    if not isinstance(value, dict):
        return body
    if value.get("choice") == "GATHER_EVIDENCE":
        selected = {
            k: state["project_graph"][k]
            for k in (
                "work_product_states",
                "channel_requests",
                "recent_public_test_receipts",
                "peer_findings",
                "owner_next_steps",
            )
            if k in state["project_graph"]
        }
        former.stream.append(
            log,
            dict(
                decision=state["decision_key"],
                action="GATHER_EVIDENCE",
                fields=list(selected),
                digest=identity(selected),
            ),
        )
        more = deepcopy(wire)
        more["tools"][0]["function"]["parameters"]["properties"]["choice"]["enum"].remove(
            "GATHER_EVIDENCE"
        )
        packet = json.loads(more["messages"][-1]["content"])
        packet["expanded_public_evidence"] = selected
        more["messages"][-1]["content"] = json.dumps(packet, ensure_ascii=False)
        body = deepcopy(ask(more, phase + "-public-read"))
        fn, value = choice(body)
    if isinstance(value, dict) and value.get("choice") in ("DEFER", "GATHER_EVIDENCE"):
        former.stream.append(
            log,
            dict(
                decision=state["decision_key"], action="DEFER", reevaluation=value.get("reevaluate")
            ),
        )
        value["choice"] = "ABSTAIN"
        fn["arguments"] = json.dumps(value)
    return body


def make_observer(trail, pk, seed, arm):
    parent = former.native_observer(
        trail, pk, seed, {"K": "K", "O0": "OSA-ID", "OE": "OSA-ID-E"}[arm], []
    )

    class Pilot(parent):
        def attach(self, *args):
            super().attach(*args)
            self.lifecycle = {}
            self.cut = None

        def observe(self, outcome, facts):
            visible = super().observe(outcome, facts) or {}
            changes = []
            for k, r in self.w.control().get("channel_requests", {}).items():
                state = {
                    field: r.get(field)
                    for field in ("sender", "recipient", "tasks", "status", "tool", "patch_id")
                }
                if self.lifecycle.get(k) == state:
                    continue
                self.lifecycle[k] = state
                e = dict(
                    task=pk["task"],
                    request=k,
                    step=self.rt.opportunities,
                    state=state,
                    organization_version=self.w.control()["version"],
                    postcondition="permission state only; work impact requires later evidence",
                )
                former.stream.append(self.native_out / "relation-transitions.jsonl", e)
                changes.append(e)
            if arm != "K" and changes and not visible and not self.w.protocol()["terminal"]:
                visible = {
                    "coverage": self.envelope("public organization relationship changed"),
                    "event_id": identity(changes),
                    "work_event": {"type": "relationship_update", "changes": changes},
                }
            self.cut = visible
            return visible

        def after_event(self, prepared, rt, outcome, osa_tokens):
            if arm != "OE" or not self.cut or self.w.protocol()["terminal"]:
                return
            dest = self.native_out / "first-eligible"
            if (dest / "eligibility.json").exists() or (dest / "capture-error.json").exists():
                return
            state = former.stream.managed.policy.public_state(self.w, rt, self.cut, "O-DYNAMIC")
            if not state["candidates"] or not any(
                self.cut.get(k) for k in ("work_event", "incident", "coverage")
            ):
                return
            dest.mkdir(exist_ok=True)
            try:
                checkpoint_save(
                    prepared, rt, dest / "checkpoint", control_state=self.checkpoint_state(self.cut)
                )
                save(dest / "eligibility.json", dict(**self.cut, prefix_osa_tokens=osa_tokens))
                save(
                    dest / "boundary.json",
                    dict(
                        state_sha256=identity(state),
                        decision_key=state["decision_key"],
                        opening_tokens=seed["tokens"],
                        active_members=list(rt.labels),
                        step=rt.opportunities,
                        remaining_team_tokens=TEAM
                        - seed["tokens"]
                        - osa_tokens
                        - rt.owner.adapter.ledger.actual,
                    ),
                )
            except Exception as exc:
                save(dest / "capture-error.json", dict(reason=repr(exc)))

    # The helper layer installs the same managed feedback hooks on a fresh fork,
    # without re-running the opening, which is already present in the checkpoint.
    Pilot.feedback_parent = next(
        cls for cls in Pilot.__mro__ if cls.__module__ == "qualify_adaptation_helpers_r2"
    )
    return Pilot


def resumed_observer(parent, trail, cut):
    class Fork(parent):
        account_prefix_strategy = True

        def attach(self, w, rt, row, out, signals, public_task):
            # Restoration supplies the original opening and member sessions.
            self.feedback_parent.attach(self, w, rt, row, out, signals, public_task)
            trail.world, trail.rt = w, rt
            self.native_out = out
            self.events = []
            self.announced = set()
            self.lifecycle = {}
            self.cut = None

        def resume(self, facts):
            from proworksim.software_sdk_resume_v203_3_4 import read as load_cut

            control = load_cut(self.checkpoint)[0]["control_state"]
            expected = dict(facts)
            expected.pop("prefix_osa_tokens", None)
            if control["evidence"] != expected:
                raise ValueError("Fork evidence changed")
            self.prefix_events = control.get("prefix_events", [])
            for idx, o in enumerate(self.prefix_events, 1):
                self.progress.observe(idx, o)
            if control.get("coordination_observer"):
                self.coordination = type(self.coordination).restore(
                    control["coordination_observer"]
                )
                self.w.coordination_candidates = self.coordination.current()
            self.w.last_public_refusal = control.get("last_public_refusal")
            # Rebuild observer caches from the exact pre-call public packet. These are
            # input evidence recorded before either trial or the original OSA reply.
            boundary = read(cut / "boundary.json")
            original = read(cut.parent / "decisions" / f"{boundary['step']:04d}" / "state.json")
            review = original["project_graph"].get("work_review", {})
            activity = (expected.get("coverage") or {}).get("activity", {})
            if "opportunities_since_effective_progress" in activity:
                self.progress.last_progress = (
                    activity["step"] - activity["opportunities_since_effective_progress"]
                )
            self.latest = deepcopy(review.get("latest_scoped_receipts", {}))
            self.history = deepcopy(review.get("prior_decisions", []))
            for ob in original["obligation_graph"].values():
                for test in ob.get("behavior_checks", []):
                    if test.get("check"):
                        self.progress.checks[test["requirement_id"]] = deepcopy(test["check"])
            self.gate.restore_public_comparisons(self.w.state["software_events"])
            self.gate.last_progress = self.rt.opportunities
            self.lifecycle = {
                k: {
                    f: r.get(f)
                    for f in ("sender", "recipient", "tasks", "status", "tool", "patch_id")
                }
                for k, r in self.w.control().get("channel_requests", {}).items()
            }
            trail.snapshot(self.w, self.rt.opportunities, "fork_before_decision")
            return expected

        def after_event(self, *args):
            return None

    return Fork


def frozen_keep(state):
    member = next(m for m, s in state["organization_graph"]["members"].items() if s == "live")
    return dict(
        choice="KEEP",
        assessment=dict(
            event="Preregistered one-decision KEEP",
            evidence=[next(iter(state["project_graph"]))],
            confidence="high",
        ),
        current_path=dict(
            actor=member,
            next_action="Continue the current public work package",
            obligation="Current assigned work",
            blocker="Keep the existing organization at this decision",
        ),
        comparison="Controlled KEEP at this checkpoint; subsequent strategy uses the same policy.",
        reevaluate=dict(trigger="New public event", evidence="Subsequent public work or tests"),
    )


class ResumedFeatureBenchActor(FeatureBenchActor):
    def __init__(self, row, folder, *, resume_test_calls=0):
        # This scorer uses the native request's monotone call index. The SDK
        # restores the original source runner counter before the next action.
        super().__init__(row, folder)
        self.inherited_calls = resume_test_calls

    def start(self):
        super().start()
        save(self.folder / "inherited-test-count.json", dict(sdk_calls=self.inherited_calls))
        return self


def branch(iid, arm, *, workflow_module=None, dynamic_override=None, experience=True, pair_source="OE",
           replay_selected=False, block_group=None, parent_generation=None, verification_arms=(), restored_state=None):
    p = freeze()
    row = row_for(iid)
    root = GEN / arm / iid
    paired = arm in (pair_source + "-KEEP", pair_source + "-ADAPT") or arm in verification_arms
    dynamic = arm != "K" if dynamic_override is None else dynamic_override
    parent_root = (parent_generation or GEN) / pair_source / iid
    cut = parent_root / "episode/first-eligible"
    if (arm not in ARMS and not paired) or iid not in p["pilot"]:
        raise ValueError("Outside pilot")
    block = read(GEN / ("pair-blocks" if paired else block_group or "blocks") / (iid + ".json"))
    root.mkdir(parents=True, exist_ok=True)
    with (root / "attempt.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if (root / "generation-status.json").exists():
            return
        if (root / "started.json").exists():
            raise RuntimeError("Existing physical attempt requires reconciliation")
        pk = eligible_opening(row)
        if experience and digest(BANK) != p["experience_bank_sha256"]:
            raise ValueError("Frozen experience library changed")
        save(
            root / "started.json",
            dict(
                task=iid,
                arm=arm,
                time=time.time(),
                runner_sha256=digest(Path(__file__)),
                input_sha256=identity(pk),
            ),
        )
        res = dict(
            task=iid,
            arm=arm,
            episode=str((root / "episode").relative_to(ROOT)),
            status="technical_unknown",
        )
        try:
            bank = cases() if experience else []
            seed = (
                read(parent_root / "opening.json")
                if paired
                else opening_seed(root, row, arm, pk, p, bank)
            )
            inherited = 0
            expected_state = None
            if paired:
                boundary = read(cut / "boundary.json")
                inherited = (
                    read(cut / "checkpoint/manifest.json")["prefix_tokens"]
                    + read(cut / "eligibility.json")["prefix_osa_tokens"]
                )
                assert TEAM - seed["tokens"] - inherited == boundary["remaining_team_tokens"]
                expected_state = read(
                    cut.parent / "decisions" / f"{boundary['step']:04d}" / "state.json"
                )
                if replay_selected:
                    expected_state = read(cut / "resume-state.json")
                if restored_state is not None:
                    expected_state = restored_state
                if expected_state["project_graph"].get("completed_public_cases"):
                    public_receipts = expected_state["project_graph"]["completed_public_cases"]
                else:
                    public_receipts = []
                save(
                    root / "inherited-prefix.json",
                    dict(
                        manifest=block["manifest"],
                        tokens=inherited,
                        opening_tokens=seed["tokens"],
                        phase="pre-decision",
                    ),
                )

            if not (root / "opening.json").exists():
                save(root / "opening.json", seed)
            limit = TEAM - seed["tokens"]
            trail = VersionTrail(root / "episode")
            trail.ada_candidates = []
            fn, _ = former.stream.runtime_generate(trail, team_tokens=limit)
            if workflow_module is not None:
                fn = clone_function(fn, {**fn.__globals__, "workflow": workflow_module})
            base = fn.__globals__["policy"]

            first_fork = True
            if paired:
                trail.public.extend(public_receipts)

            def assess(state, ask):
                nonlocal first_fork
                if paired and first_fork:
                    first_fork = False
                    fields = (
                        "project_graph",
                        "organization_graph",
                        "obligation_graph",
                        "execution_access",
                        "candidates",
                        "resources",
                    )
                    checks = {k: identity(state[k]) == identity(expected_state[k]) for k in fields}
                    save(
                        root / "fork-equivalence.json",
                        dict(
                            checks=checks,
                            project_facts_sha256=identity(state["project_graph"]),
                            manifest=block["manifest"],
                        ),
                    )
                    if not all(checks.values()):
                        raise RuntimeError("Restored decision facts, options or budget differ")
                    if arm == pair_source + "-KEEP" or arm in verification_arms:
                        decision = frozen_keep(state)
                        return decision, [dict(phase="preregistered_keep", reply=decision)]
                    if replay_selected:
                        decision = read(cut / "selected-proposal.json")
                        if decision["choice"] not in state["candidates"]:
                            raise ValueError("Selected candidate is not executable in the restored state")
                        return decision, [dict(phase="frozen_parent_decision", reply=decision)]
                try:
                    options = (
                        cards(bank, "response", state, pk["repo"]) if experience and (arm == "OE" or paired) else []
                    )
                except (ValueError, KeyError, TypeError, AttributeError) as exc:
                    former.stream.append(
                        root / "retrieval-errors.jsonl",
                        dict(
                            decision=state["decision_key"],
                            error=repr(exc),
                            state_sha256=identity(state),
                            disposition="unavailable; OSA receives no card at this opportunity",
                        ),
                    )
                    options = []

                shown, readout = select_cards(
                    row["exposure"],
                    options,
                    ask,
                    "dynamic",
                    "activate_organization",
                    dict(
                        obligations=state["obligation_graph"],
                        resources=state["resources"],
                        relations=former.stream.managed.policy.snapshot(trail.world)["work"],
                    ),
                )

                def send(wire, phase):
                    if experience:
                        wire = former.choice.add_memories(wire, shown)
                    body = json.loads(wire["messages"][-1]["content"])
                    body["public_anomaly_candidates"] = trail.ada_candidates[-3:]
                    wire["messages"][-1]["content"] = json.dumps(
                        body, ensure_ascii=False, separators=(",", ":")
                    )
                    return disposition_wire(
                        wire, phase, state, ask, root / "organization-reads.jsonl"
                    )

                d, trace = base.assess(state, send)
                former.stream.append(
                    root / "experience.jsonl",
                    dict(
                        key=state["decision_key"],
                        shown=shown,
                        second_read=readout,
                        choice=d.get("choice"),
                        reevaluation=d.get("reevaluate"),
                    ),
                )
                return d, trace

            run = clone_function(
                fn,
                {**fn.__globals__, "policy": SimpleNamespace(**{**vars(base), "assess": assess})},
            )
            lane = f"{V}-{arm}"
            meter = Meter(
                row,
                lane,
                limit - (inherited if paired else 0),
                path=ROOT / p["ledger"],
                cash_limit=block["cap"],
                version=V,
            )
            observer = make_observer(trail, pk, seed, "OE" if paired else arm)
            if paired:
                observer = resumed_observer(observer, trail, cut)
            run(
                row,
                root / "episode",
                meter,
                dynamic=dynamic,
                mode="O2" if dynamic else "K",
                actor_type=(ResumedFeatureBenchActor if paired else FeatureBenchActor)
                if row["benchmark"] == "FeatureBench"
                else None,
                observer_type=observer,
                checkpoint=cut / "checkpoint" if paired else None,
            )
            end = read(root / "episode/result.json")
            res.update(
                status=end["status"],
                error=end.get("error"),
                termination=end.get("termination"),
                active_final=end.get("final_members"),
            )
        except Exception as exc:
            import traceback

            res.update(error=repr(exc), traceback=traceback.format_exc())
        from proworksim.software_submission_receipts import submission_receipts
        try:
            res["submission_attempts"] = submission_receipts(root / "episode/runtime/experience.jsonl")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            res["submission_attempts"] = dict(available=False, error=str(exc))
        accounts = {
            s: usage(iid, f"{V}-{arm}" + s, path=ROOT / p["ledger"]) for s in ("", "-opening")
        }
        logical = sum(v.get("settled", {}).get("tokens", 0) for v in accounts.values())
        if paired and (root / "inherited-prefix.json").exists():
            ancestry = read(root / "inherited-prefix.json")
            logical += ancestry["tokens"] + ancestry["opening_tokens"]
        assert logical <= TEAM
        save(
            root / "generation-status.json",
            dict(**res, accounts=accounts, logical_tokens=logical, finished=time.time()),
        )


def invoke(*args):
    cmd, env = launch_spec([str(Path(__file__).resolve()), *args])
    logs = GEN / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    with (logs / ("-".join(args) + ".log")).open("ab") as f:
        return subprocess.run(cmd, env=env, cwd=ROOT, stdout=f, stderr=subprocess.STDOUT).returncode


def score(iid, arm):
    from run_experience_panel_v275 import score_branch

    row = row_for(iid)

    def grade(i, method):
        if row["benchmark"] == "Verified":
            code = invoke("official", i, method)
            ref = ROOT / "runs/coding-baselines-25-20261130/scores" / V / method / i / "score.json"
        else:
            code = fb_score(i, method)
            ref = (
                ROOT
                / "runs/coding-baselines-25-20261130/scores"
                / V
                / method
                / i
                / "transport-r2/score.json"
            )
        return dict(
            **(read(ref) if ref.exists() else dict(resolved=None, reason=f"scorer exit {code}")),
            receipt=str(ref.relative_to(ROOT)),
        )

    clone_function(score_branch, {**score_branch.__globals__, "GEN": GEN, "grade": grade})(iid, arm)


def fb_score(iid, method, revision=None):
    import os

    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV", "LD_LIBRARY_PATH")
    }
    return subprocess.run(
        [str(FBPY), str(Path(__file__).with_name("grade_featurebench_v294.py")), iid, method, *([revision] if revision else [])],
        env=env,
        cwd=ROOT,
    ).returncode


def go():
    p = freeze()
    if not (DEST / "zero-api-controls.json").exists():
        raise RuntimeError("Missing native and replay controls")
    GEN.mkdir(exist_ok=True, parents=True)
    with (
        (GEN / "coordinator.lock").open("a") as lock,
        ThreadPoolExecutor(3) as workers,
        ThreadPoolExecutor(2) as graders,
    ):
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        summaries = []
        for iid in p["pilot"]:
            row = row_for(iid)
            if row["benchmark"] == "FeatureBench":
                results = [
                    ROOT
                    / "runs/coding-baselines-25-20261130/scores"
                    / V
                    / m
                    / iid
                    / "transport-r2/score.json"
                    for m in ["gold", "empty"]
                ]
                if not all(f.exists() for f in results) or [
                    read(f)["resolved"] for f in results
                ] != [True, False]:
                    summaries.append(dict(task=iid, status="environment_not_admitted"))
                    continue
            else:
                assert any(
                    v["task"] == iid and v["admitted"]
                    for v in read(VER / "environment-controls.json")["rows"]
                )
            with db(ROOT / p["ledger"]) as c:
                paid, held = c.execute(
                    "select coalesce(sum(case when status='settled' then amount else 0 end),0),coalesce(sum(case when status='pending' then amount else 0 end),0) from calls"
                ).fetchone()
            b = GEN / "blocks" / (iid + ".json")
            if not b.exists():
                if p["cash_ceiling"] - paid - held < p["reserve_per_triple"]:
                    summaries.append(dict(task=iid, status="insufficient_complete_block"))
                    continue
                freeze_file(
                    b,
                    dict(
                        task=iid,
                        cap=paid + held + p["reserve_per_triple"],
                        reserved=p["reserve_per_triple"],
                        paid_at_start=paid,
                    ),
                )
            jobs = {workers.submit(invoke, "worker", iid, a): a for a in ARMS}
            for done in as_completed(jobs):
                a = jobs[done]
                exitcode = done.result()
                f = GEN / a / iid / "generation-status.json"
                status = read(f)["status"] if f.exists() else "missing_worker_receipt"
                summaries.append(dict(task=iid, arm=a, status=status, exit=exitcode))
                save(GEN / "queue.json", summaries)
                if status == "closed":
                    graders.submit(invoke, "score", iid, a)
        save(GEN / "queue.json", summaries)


if __name__ == "__main__":
    cmd, *args = sys.argv[1:]
    if cmd == "go":
        go()
    elif cmd == "worker":
        branch(*args)
    elif cmd == "score":
        score(*args)
    elif cmd == "official":
        from score_verified25 import score as official

        path = (
            ROOT / "runs/coding-baselines-25-20261130/scores" / V / args[1] / args[0] / "score.json"
        )
        if not path.exists():
            official(args[0], args[1], V, V, frozen_panel=DEST / "protocol.json")
