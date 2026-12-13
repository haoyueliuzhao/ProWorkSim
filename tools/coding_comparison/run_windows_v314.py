"""Fresh common SDK prefixes followed by four counterbalanced, isolated worker windows."""

from concurrent.futures import ThreadPoolExecutor, as_completed
import fcntl, json, sqlite3, subprocess, sys, traceback
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_team_v311 as prev
from initial_budget_v266 import Meter, usage
from run_offline_scorer_v096 import launch_spec
from proworksim import software_organization_context_v313 as ctx
from proworksim import software_sdk_resume_v203_3_4 as sdk

old = prev.old
ROOT = old.ROOT
V = "osa-complement-v314"
GEN = prev.GEN.with_name(V)
DEST = prev.DEST.with_name(V)
PLAN = DEST / "protocol.json"
BASE = DEST.with_name("osa-team-v312")
CHECK = DEST.with_name("osa-context-v313") / "checks.json"
CASH = prev.CASH
TEAM = 1_500_000
CAP = 760_922_957_520
ARMS = "ABCD"
PREFIX = "prefix"
SOURCE = old.read(BASE / "protocol.json")
ROWS = {x["instance_id"]: x for x in SOURCE["rows"]}
TASKS = list(ROWS)
CONTROLS = {"join": TASKS[0], "transfer": TASKS[1]}
PAUSE = GEN / "PAUSE"


def packet(task):
    q = old.read(BASE / "inputs" / (task + ".json"))
    if old.identity(q) != ROWS[task]["input_sha256"]:
        raise ValueError("changed input")
    return dict(q, team_tokens=TEAM)


def ledger():
    with sqlite3.connect(CASH.as_uri() + "?mode=ro", uri=True) as db:
        return db.execute(
            "select sum(case when status='settled' then amount else 0 end),sum(case when status='pending' then amount else 0 end) from calls"
        ).fetchone()


class Account(Meter):
    def reserve(self, slot, rid, upper):
        if PAUSE.exists():
            raise RuntimeError("paused")
        return super().reserve(slot, rid, upper)


def protocol():
    gate = old.read(CHECK)
    if not gate["passed"] or gate["source"] != old.digest(Path(ctx.__file__)):
        raise ValueError("SDK revision")
    return dict(
        version=V,
        rows=SOURCE["rows"],
        public_panel=old.digest(BASE / "protocol.json"),
        sources={
            p.name: old.digest(p)
            for p in (
                Path(__file__),
                Path(ctx.__file__),
                Path(prev.team.__file__),
                Path(prev.r.pilot.former.stream.__file__),
                Path(sdk.__file__),
            )
        },
        checks=old.digest(CHECK),
        budget=dict(
            ledger=str(CASH.relative_to(ROOT)),
            opening=CAP - 200_000_000_000,
            ceiling=CAP,
            available=200_000_000_000,
            unit="nanoyuan",
            admission_estimate_yuan_per_block=10,
        ),
        worker_limit=24,
        team_tokens=TEAM,
        cut_after=4,
        model="deepseek-flash",
        thinking=False,
        fixed_openings={i: prev.r.base.graph(packet(i)) for i in TASKS},
        design=dict(A="generic", B="complementary prompt", C="evidence view", D="both"),
        prompts=dict(
            core=ctx.CORE,
            complementary=ctx.COMPLEMENT,
            generic=ctx.GENERIC,
            summary=ctx.SUMMARY,
            close=ctx.CLOSING,
        ),
        primary="Evidence-backed new information presented to and used by a different worker, subject to source and chronology review.",
        outcomes=[
            "distinct perspective",
            "new versus confirming evidence",
            "nonduplicate work",
            "observed adoption",
            "implemented change",
            "final version check",
            "cost",
        ],
        controls=CONTROLS,
        control_design="Two separate prescribed live changes, at most four post-activation opportunities. Never include them in A-D.",
        condition="Same fixed pair and public task. Four live prefix opportunities. Prefix charged logically per branch, physically once. No hidden tests or official scoring. No experiment memories, training or C/N.",
    )


def activate_control(w, rt, team, kind, folder):
    native = ctx.native
    raw = dict(
        trigger={
            "id": "control-" + kind,
            "type": "organization_fit",
            "step": rt.opportunities,
            "possible_gaps": ["workload change"],
        }
    )
    state = native.public_state(w, rt, raw, "O-DYNAMIC")
    state["exit_risks"] = {m: ctx.exit_risks(w, m) for m in state["execution_access"]}
    state = ctx.previous.extend_state(w, rt, state, "O-DYNAMIC")
    options, products, _ = ctx.menu(state)

    def eligible(c):
        ops = {o["operation"] for o in c["operations"]}
        if kind == "join":
            return {"JOIN", "ROLE", "TURN"} <= ops
        return "predecessor" in c["artifact"] and {"OWNER", "LINK", "ROLE"} <= ops

    key = next((k for k, c in options["choices"].items() if eligible(c)), None)
    if key is None:
        old.save(folder / "control.json", dict(status="no_eligible_change", kind=kind))
        raise ValueError("No legal control change")
    decision = prev.r.ORG.choice_data(state, key, "unbalanced load", "handoff outcome")
    decision["product"] = products[key]
    rec = team.apply(w, rt, state, decision)
    after = native.snapshot(w)
    old.save(
        folder / "control.json",
        dict(
            kind=kind,
            before=state["organization_graph"],
            receipt=rec,
            after=after,
            prescribed=True,
            producer=options["choices"][key]["producer"],
        ),
    )
    if rec["status"] != "CHANGE":
        raise RuntimeError("Control not activated")


def observer(trail, pk, seed, arm, team, cp):
    class Observer:
        def __init__(self, checkpoint, condition, mode):
            self.checkpoint = checkpoint

        def attach(self, w, rt, task, out, signals, public):
            self.w = trail.world = w
            self.rt = trail.rt = rt
            self.out = out
            if (
                public["problem_statement"] != pk["issue"]
                or public["base_commit"] != pk["base_commit"]
            ):
                raise ValueError("Public identity mismatch")
            if self.checkpoint:
                return
            w.freeze_worker_graph()
            rec = ctx.previous.prior.opening.activate(w, rt, pk, seed)
            with w.store.lock():
                w.state = w.store.load()
                w.audit_state()["opening_file_hints"] = [c["path"] for c in pk["code"]]
                w.store.save(w.state)
            for m in rt.labels:
                rt.policies[m].conversation.send_message(
                    json.dumps(ctx.opening_card(w, m, pk), ensure_ascii=False)
                )
            old.save(out / "opening-contract.json", dict(plan=old.identity(seed), receipt=rec))
            trail.snapshot(w, 0, "opening")

        def resume(self, facts):
            boundary = old.read(cp.parent / "boundary-v314.json")
            assert facts == {} and self.rt.opportunities == 4
            if old.identity(ctx.native.snapshot(self.w)) != boundary["graph_hash"]:
                raise ValueError("Graph drift")
            if (
                old.read(self.out / "fork.json")["proof"]["checkpoint_identity"]
                != boundary["checkpoint"]
            ):
                raise ValueError("Wrong branch checkpoint")
            self.w.projections = boundary["version_history"]
            trail.public = boundary["public"]
            trail.snapshot(self.w, 4, "restored")
            if arm in CONTROLS:
                activate_control(self.w, self.rt, team, arm, self.out)
            return {}

        def observe(self, o, facts):
            act = (o.get("decision") or {}).get("action")
            val = (o.get("response") or {}).get("result") or {}
            if act in ("run_tests", "run_patch_review_tests") and val.get("executed"):
                log = self.out / "actor/case-commands.jsonl"
                if log.exists():
                    trail.deliver(json.loads(log.read_bytes().splitlines()[-1]), "worker check")
            trail.snapshot(
                self.w,
                self.rt.opportunities,
                "worker",
                dict(member=o.get("worker_id"), action=act, ok=(o.get("response") or {}).get("ok")),
            )
            return {}

        def after_event(self, prepared, rt, o, osa_tokens):
            if arm == PREFIX and rt.opportunities == 4 and not self.w.protocol()["terminal"]:
                proof = sdk.save(
                    prepared,
                    rt,
                    cp,
                    control_state=dict(stage=V, task=pk["task"], opening=old.identity(seed)),
                )
                old.freeze_file(cp.parent / "eligibility.json", {})
                old.freeze_file(
                    cp.parent / "boundary-v314.json",
                    dict(
                        checkpoint=proof["identity"],
                        graph_hash=old.identity(ctx.native.snapshot(self.w)),
                        version_history=self.w.projections,
                        public=trail.public,
                        step=rt.opportunities,
                        tokens=proof["prefix_tokens"],
                    ),
                )
                return "captured"
            if arm in CONTROLS and rt.opportunities >= 8:
                return "control_window"

    return Observer


def run(i, arm, plan):
    if not (arm in [PREFIX, *ARMS] or CONTROLS.get(arm) == i):
        raise ValueError(arm)
    root = GEN / arm / i
    cp = GEN / PREFIX / i / "episode" / "checkpoint"
    tokens = 0 if arm == PREFIX else old.read(cp.parent / "boundary-v314.json")["tokens"]
    if PAUSE.exists():
        raise ValueError("Paused")
    root.mkdir(parents=True, exist_ok=True)
    with (root / "attempt.lock").open("a") as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if (root / "started.json").exists():
            raise ValueError("Never retry a started identity")
        old.freeze_file(root / "started.json", dict(arm=arm, task=i, prefix=tokens))
        lane = V + "-" + arm
        try:
            meter = Account(ROWS[i], lane, TEAM - tokens, path=CASH, cash_limit=CAP, version=V)
            ep = root / "episode"
            trail = prev.r.pilot.VersionTrail(ep)
            strategy = ctx.Strategy(arm in CONTROLS)
            stack = ctx.workflow(strategy, SOURCE["behavior_scope"][i], arm if arm in ARMS else "A")
            fn, _ = prev.r.pilot.former.stream.runtime_generate(trail, team_tokens=TEAM)
            runtime = fn.__globals__["runtime"]
            first = SimpleNamespace(**{**vars(runtime.first), "INSTRUCTION": ctx.CORE})
            rt = SimpleNamespace(**{**vars(runtime), "first": first})
            generate = old.bind(fn, workflow=stack, runtime=rt)
            generate(
                ROWS[i],
                ep,
                meter,
                checkpoint=cp if arm != PREFIX else None,
                dynamic=False,
                mode="K",
                observer_type=observer(
                    trail, packet(i), plan["fixed_openings"][i], arm, strategy, cp
                ),
            )
            status = old.read(ep / "result.json")
        except Exception as e:
            status = dict(
                status="technical_unknown", error=repr(e), traceback=traceback.format_exc()
            )
        status["actual_usage"] = usage(i, lane, path=CASH)
        status["condition"] = arm
        old.save(root / "generation-status.json", status)


def dispatch(i, a):
    path = GEN / a / i
    done = path / "generation-status.json"
    if not (path / "started.json").exists() and not PAUSE.exists():
        cmd, env = prev.batch.launch_spec([__file__, "worker", i, a])
        (GEN / "logs").mkdir(exist_ok=True)
        (GEN / "scratch").mkdir(exist_ok=True)
        env["TMPDIR"] = str(GEN / "scratch")
        with (GEN / "logs" / (a + "-" + i + ".log")).open("ab") as log:
            subprocess.run(cmd, env=env, stdout=log, stderr=log, cwd=ROOT)
    return old.read(done)["status"] if done.exists() else "incomplete"


def queue(jobs):
    with ThreadPoolExecutor(24) as pool:
        futures = {pool.submit(dispatch, i, a): (i, a) for i, a in jobs}
        for fut in as_completed(futures):
            i, a = futures[fut]
            value = str(fut.exception() or fut.result())
            print(i, a, value, flush=True)


def main():
    cmd, *args = sys.argv[1:]
    if cmd == "freeze":
        if ledger() != (CAP - 200_000_000_000, 0):
            raise RuntimeError("Cash amendment mismatch")
        GEN.mkdir(exist_ok=True)
        DEST.mkdir(exist_ok=True)
        old.freeze_file(PLAN, protocol())
        return
    plan = old.read(PLAN)
    if plan != protocol():
        raise ValueError("Protocol drift")
    if cmd == "worker":
        return run(*args, plan)
    with (CASH.parent / "queue.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if cmd == "prefix":
            queue([(i, PREFIX) for i in TASKS])
        elif cmd == "branches":
            tasks = [i for i in TASKS if (GEN / PREFIX / i / "episode/boundary-v314.json").exists()]
            used, held = ledger()
            count = max(0, (CAP - used - held) // 10_000_000_000)
            queue([(i, a) for i in tasks[:count] for a in ARMS])
            queue([(i, a) for a, i in CONTROLS.items() if i in tasks[:count]])
        else:
            raise ValueError(cmd)


if __name__ == "__main__":
    main()
