"""CPU-only exit rehearsal with fresh SDK members. Never access paid worker workspaces."""

from pathlib import Path
from tempfile import TemporaryDirectory
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_team_v311 import fixture, choose, Signals, run, team, old, r


def test():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        actor = team.Strategy(True)
        stack = team.workflow(actor, run.scope(run.TASKS[0]))

        def exercise(w, rt, out):
            requirements = [
                dict(id=k, exact_public_quote=k) for k in w.dynamic()["work"]["work_root"]["scope"]
            ]
            pk = dict(
                task=run.TASKS[0],
                issue="fixture",
                obligations=requirements,
                confirmed_prerequisites=[],
                code=[],
                relations=[],
                candidate_member={"eligible": True},
                team_tokens=5000000,
                base_commit="fixture",
            )
            seed = team.construct(
                pk, r.base.graph(pk), choose("parallel_implementation", "compatibility", "R2")
            )
            trail = r.pilot.VersionTrail(out)
            trail.ada_candidates = []
            obs = old.bind(r.observer, scope=run.scope)(
                trail, pk, dict(status="fixture", graph=seed, tokens=0), r.policy.DYNAMIC
            )(None, "coverage", "O2")
            obs.attach(
                w,
                rt,
                dict(instance_id=pk["task"], requirements=requirements),
                out,
                Signals(),
                dict(
                    instance_id=pk["task"],
                    problem_statement=pk["issue"],
                    base_commit=pk["base_commit"],
                ),
            )
            for _ in range(3):
                rt.select_next()
                assert rt.step()["response"]["ok"]

            def state():
                raw = dict(
                    coverage=obs.envelope("organization_fit"),
                    trigger=dict(type="organization_fit", id="control"),
                    event_id="control",
                )
                s = team.native.public_state(w, rt, raw, "O-DYNAMIC")
                s["exit_risks"] = {m: team.exit_risks(w, m) for m in s["execution_access"]}
                return team.extend_state(w, rt, s, "O-DYNAMIC")

            s = state()
            before = team.native.snapshot(w)
            task = "partner_implementation"
            assert before["work"][task]["owner"] == team.PEER
            packet, products, _ = team.menu(s)

            def retires(row):
                return any(
                    o["operation"] == "RETIRE" and o["member"] == team.PEER
                    for o in row["operations"]
                )

            k = next(key for key, row in packet["choices"].items() if retires(row))
            candidate = s["candidates"][k]
            assert any(
                x["operation"] == "OWNER" and x["task"] == task for x in candidate["operations"]
            )
            unsafe = {
                **candidate,
                "operations": [x for x in candidate["operations"] if x["operation"] != "OWNER"],
            }
            try:
                team.native.graph.validate(w, rt, "O-DYNAMIC", unsafe)
            except ValueError as exc:
                denial = str(exc)
            else:
                raise AssertionError("missing successor accepted")
            # Real pending recipient on a different package; exit must no longer be offered.
            with w.store.lock():
                w.state = w.store.load()
                w.dynamic()["work"]["implementation"]["product_recipient"] = team.PEER
                w.store.save(w.state)
            blocked = state()
            assert "implementation" in blocked["exit_risks"][team.PEER]
            assert not any(retires(x) for x in team.menu(blocked)[0]["choices"].values())
            with w.store.lock():
                w.state = w.store.load()
                w.dynamic()["work"]["implementation"]["product_recipient"] = team.SIGNER
                w.store.save(w.state)
            s = state()
            packet, products, _ = team.menu(s)
            d = team.shared.choice_data(s, k, "release completed duty", "new public evidence")
            d["product"] = products[k]
            receipt = actor.apply(w, rt, s, d)
            after = team.native.snapshot(w)
            assert receipt["status"] == "CHANGE" and team.PEER not in w.live_members()
            assert (
                after["work"][task]["owner"] == team.SIGNER
                and after["work"][task]["authors"] == before["work"][task]["authors"]
            )
            return dict(
                negative_without_successor=denial,
                pending_recipient_blocked=True,
                operations=receipt["completed"],
                owner_after=after["work"][task]["owner"],
                roster_before=before["members"],
                roster_after=after["members"],
                api_calls=0,
            )

        result = old.bind(fixture.exercise, install=stack.install)(
            root,
            graph_control=exercise,
            scripted_action=lambda m, wire: ("list_files", {}),
            execution_factory=stack.Execution,
        )
        old.save(run.DEST / "exit-control.json", result)
        print(result)


if __name__ == "__main__":
    test()
