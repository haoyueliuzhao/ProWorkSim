"""Prospective collection of natural dependency/merge/regression cuts, with whole-block funding."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
import fcntl, sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import run_react_v264 as trial
import run_decision_v263 as panel
from proworksim.software_fixed_organization_clone_v131 import clone_function
from proworksim.software_sdk_resume_v203_3_4 import save as capture
from proworksim.software_benchmark_deepseek_api_v203_2_3 import validate_payload
from jsonschema import Draft202012Validator

V = "osa-react-v264-prospective"
ART = trial.ART / "prospective"
OUT = trial.cash.RUN / "generation" / V
ROOT, read, save = trial.ROOT, trial.read, trial.save
MAX_WINDOW = 1000000
TARGETS = {"regression", "integration", "dependency"}


class Observe(trial.events.Observer):
    def resume(self, facts):
        self.cut_start = self.rt.opportunities
        return super().resume(facts)

    def after_event(self, prepared, rt, outcome, osa_tokens):
        ev = getattr(self, "last_qualified", None)
        orig = self.task["probe_start"]
        start = getattr(self, "cut_start", 0)
        total = rt.owner.adapter.ledger.actual + osa_tokens
        if (
            ev
            and ev["type"] in TARGETS
            and 5000000 - total >= 3 * trial.graph.ctrl.CALL_BOUND
            and not self.w.protocol()["terminal"]
        ):
            dest = OUT / self.task["instance_id"] / "found"
            dest.mkdir(parents=True, exist_ok=False)
            capture(
                prepared,
                rt,
                dest / "checkpoint",
                control_state=dict(event=ev, prefix_osa_tokens=osa_tokens),
            )
            mf = read(dest / "checkpoint/manifest.json")
            assert mf["prefix_tokens"] + osa_tokens == total
            save(
                dest / "eligibility.json",
                dict(
                    trigger=ev,
                    prefix_osa_tokens=osa_tokens,
                    logical_prefix=total,
                    window_start=orig,
                ),
            )
            return "qualified_cut"
        if (
            rt.opportunities - start >= 16
            or total - orig >= MAX_WINDOW - 2 * trial.graph.ctrl.CALL_BOUND
        ):
            return "observation_window_closed"
        return None


def freeze():
    if (ART / "protocol.json").exists():
        raise ValueError("Supplement already frozen")
    initial = read(trial.ART / "protocol.json")
    involved = {r["task"] for r in initial["cases"]}
    # Two tasks already have true archival decision evidence but no resumable event state.
    # The third is the remaining pre-edit task from the old two-package panel, without using its endpoint.
    donors = []
    for task in (
        "sympy__sympy-13615",
        "pytest-dev__pytest-5840",
        "scikit-learn__scikit-learn-25102",
    ):
        if task in involved:
            continue
        source = next(
            (
                x
                for x in read(panel.ART / "screen.json")["screened_exact"]
                if x["task"] == task and x["version"] == "222"
            ),
            None,
        )
        if source:
            row, bank = panel.screen.bank(task, ROOT / source["path"])
        else:
            rows = read(ROOT / "artifacts/coding-baselines-25-20261130/osa-retest.json")["rows"]
            row = next(r for r in rows if r["instance_id"] == task)
            bank = "artifacts/coding-baselines-25-20261130/osa-retest.json"
        c = dict(
            task=task,
            task_row=row,
            bank=bank,
            original_prefix=source["prefix_tokens"] if source else 0,
            source=source,
        )
        if source:
            dest = OUT / task / "origin"
            dest.mkdir(parents=True, exist_ok=False)
            (dest / "checkpoint").symlink_to(ROOT / source["path"], target_is_directory=True)
            save(dest / "eligibility.json", dict(trigger=source["trigger"]))
        donors.append(c)
    assert len(donors) + len(initial["cases"]) <= 8
    save(
        ART / "protocol.json",
        dict(
            version=V,
            cap=trial.CAP,
            donors=donors,
            policy="At most 16 new natural opportunities or 1M new team tokens in a common watch; finish ongoing calls. No fabricated triggers. Before observation reserve a full K/O1/O2 block of 3 times the remaining per-team tokens at 8 CNY/M plus 35,001 review tokens. If a truly blocked dependency, merge conflict or observed regression arrives, save before its decision, then independent review. Run all three arms on the same qualified cut. Nonarrival and reviewer refusal consume only the observed cost. No replacement. Main five blocks have cash priority.",
            code={
                **initial["code"],
                str(Path(__file__).relative_to(ROOT)): trial.sha256(
                    Path(__file__).read_bytes()
                ).hexdigest(),
            },
        ),
    )
    print([r["task"] for r in donors])


def child(c, arm):
    task = c["task"]
    r = {**c["task_row"], "probe_start": c["original_prefix"]}
    verify_release()
    if arm == "WATCH":
        cp = OUT / task / "origin/checkpoint" if c["source"] else None
        remaining = 5000000 - c["original_prefix"]
        mode = "O2"
        observer = Observe
    else:
        cp = OUT / task / "found/checkpoint"
        n = read(cp.parent / "eligibility.json")["logical_prefix"]
        remaining = 5000000 - n
        mode = arm
        observer = trial.TrialObserver
    meter = trial.cash.Meter(r, arm, remaining, version=V, cap=trial.CAP)
    trial.managed.generate(
        r, OUT / task / arm / "episode", meter, checkpoint=cp, mode=mode, observer_type=observer
    )


def invoke(parts, log):
    cmd, env = trial.launch_spec([str(Path(__file__).resolve()), *parts])
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("wb") as f:
        return trial.subprocess.run(cmd, env=env, stdout=f, stderr=f).returncode


def review_cut(c, found):
    # Use the actual new fork, not an earlier trajectory's suffix or score.
    task = c["task"]
    trigger = read(found / "eligibility.json")["trigger"]
    projection = clone_function(
        panel.screen.public_checkpoint,
        {**vars(panel.screen), "bank": lambda task, prefix: (dict(c["task_row"]), c["bank"])},
    )
    state, _, _ = projection(found / "checkpoint", task, trigger)
    state["resources"]["available_tokens"] = (
        5000000 - read(found / "eligibility.json")["logical_prefix"]
    )
    req = panel.reviewer(state)
    validate_payload(req, {"activate_organization"}, "agent")
    m = panel.MeteredCalls(task, c["task_row"]["index"], V, 35000, OUT / task / "cut-review")
    d = trial.policy.initial.parse(m.ask(req, "independent_review"))
    Draft202012Validator(req["tools"][0]["function"]["parameters"]).validate(d)
    return dict(review=d, trigger=trigger, packet_sha256=panel.screen.digest(state))


def verify_release():
    protocol = ART / "protocol.json"
    release = read(ART / "observation-lifecycle.json")
    assert release["protocol_sha256"] == trial.sha256(protocol.read_bytes()).hexdigest()
    code = {**read(protocol)["code"], **release["changed_files"]}
    assert all(trial.sha256((ROOT / f).read_bytes()).hexdigest() == h for f, h in code.items())


def run():
    verify_release()
    p = read(ART / "protocol.json")
    rows = {}
    with (OUT / "dispatch.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if any((OUT / r["task"] / "WATCH").exists() for r in p["donors"]):
            raise ValueError("Already started")
        for c in p["donors"]:
            t = c["task"]
            root = OUT / t
            n = 5000000 - c["original_prefix"]
            reserve = clone_function(
                trial.cash.admit_block, {**vars(trial.cash), "LIMIT": n + 11667}
            )
            # Principal batches remain first in the queue. Only settle observation if all three can be funded.
            if not reserve(t, arms=3, version=V, cap=trial.CAP):
                rows[t] = {"status": "whole_block_budget_unavailable"}
                continue
            result = {}
            try:
                rc = invoke(["worker", t, "WATCH"], root / "WATCH/launch.log")
                f = root / "WATCH/episode/result.json"
                r = (
                    read(f)
                    if f.exists()
                    else dict(status="technical_unknown", error=f"watch exit {rc}")
                )
                result.update(
                    watch={
                        k: r[k]
                        for k in ("status", "logical_tokens", "error", "termination", "osa_tokens")
                        if k in r
                    }
                )
                found = root / "found"
                if not (found / "eligibility.json").exists():
                    result["status"] = (
                        "no_qualified_cut"
                        if r["status"] in {"observation_window_closed", "closed"} and not r.get("error")
                        else "technical_unknown"
                    )
                    continue
                rev = review_cut(c, found)
                result["admission"] = rev
                if rev["review"]["verdict"] != "eligible":
                    result["status"] = "review_not_admitted"
                    continue

                def gen(a):
                    rc = invoke(["worker", t, a], root / a / "launch.log")
                    f = root / a / "episode/result.json"
                    g = (
                        read(f)
                        if f.exists()
                        else dict(status="technical_unknown", error=f"exit {rc}")
                    )
                    return {
                        k: g[k]
                        for k in (
                            "status",
                            "logical_tokens",
                            "termination",
                            "error",
                            "osa_tokens",
                            "prefix_tokens",
                            "started",
                            "finished",
                        )
                        if k in g
                    }

                with ThreadPoolExecutor(3) as pool:
                    arms = dict(zip(trial.ARMS, pool.map(gen, trial.ARMS)))
                result["arms"] = arms
                jobs = [
                    (a, k)
                    for a, r in arms.items()
                    if r["status"] == "closed"
                    for k in ("code", "delivery")
                ]

                def score(job):
                    a, k = job
                    invoke(["score", t, a, k], root / a / ("grade-" + k + ".log"))
                    f = root / a / ("score-" + k) / "receipt.json"
                    g = read(f) if f.exists() else {"status": "technical_unknown"}
                    return {
                        f: g.get(f)
                        for f in ("resolved", "status", "candidate_tree_sha256", "error")
                    }

                with ThreadPoolExecutor(2) as graders:
                    for (a, k), s in zip(jobs, graders.map(score, jobs)):
                        arms[a][k] = s
                result["status"] = "block_finished"
            except Exception as ex:
                result.update(status="technical_unknown", error=str(ex)[:450])
            finally:
                with trial.cash.db() as db:
                    db.execute(
                        "update calls set status='released',amount=0 where id=? and status='block_hold'",
                        (trial.cash.hold(t, V),),
                    )
                rows[t] = result
                save(ART / "progress.json", rows)
    save(ART / "outcomes.json", rows)
    print({t: r["status"] for t, r in rows.items()})


if __name__ == "__main__":
    cmd = sys.argv[1]
    OUT.mkdir(parents=True, exist_ok=True)
    if cmd == "freeze":
        freeze()
    elif cmd == "run":
        run()
    else:
        t, a = sys.argv[2:4]
        c = next(c for c in read(ART / "protocol.json")["donors"] if c["task"] == t)
        if cmd == "worker":
            child(c, a)
        elif cmd == "score":
            import score_project_relations_v222 as scorer

            k = sys.argv[4]
            scorer.main(
                SimpleNamespace(
                    index=c["task_row"]["index"],
                    kind=k,
                    episode=OUT / t / a / "episode",
                    output=OUT / t / a / ("score-" + k),
                ),
                task_row=c["task_row"],
            )
        else:
            raise SystemExit(2)
