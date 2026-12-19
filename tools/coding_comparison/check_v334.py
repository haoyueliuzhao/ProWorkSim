"""End-to-end OpenHands SDK controls. The scripted policy uses the actual visible schema."""

from pathlib import Path
import sys
import json
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_repair_order as r7
from check_repair_cycle import Review, Structure, Rollback
from check_candidate_handoff import Session, change, share, submit, A, B, sdk
from proworksim import software_team_v334 as team

OUT = Path(__file__).resolve().parents[2] / "artifacts" / team.VERSION


class Dynamic:
    def decide(self, w, rt, strategy, obs):
        orig = strategy.assess

        def validate(state, ask):
            def choose(wire, phase):
                assert wire["messages"][0]["content"] == team.PROMPT
                body = json.loads(wire["messages"][-1]["content"])
                assert set(body["decision_state"]) == {
                    "project_state",
                    "organization_state",
                    "work_obligations",
                    "independent_evidence",
                    "resource_state",
                }
                choice = next(k for k, c in body["choices"].items() if self.pick(c["operations"]))
                fields = wire["tools"][0]["function"]["parameters"]["properties"]
                reply = dict(
                    choice=choice,
                    capacity="gap",
                    gain="verification",
                    gap="uncovered obligation",
                    review=fields["review"]["enum"][0],
                )
                return dict(
                    choices=[
                        dict(
                            finish_reason="tool_calls",
                            message=dict(
                                tool_calls=[
                                    dict(
                                        function=dict(
                                            name="organization", arguments=json.dumps(reply)
                                        )
                                    )
                                ]
                            ),
                        )
                    ]
                )

            decision, trace = orig(state, choose)
            assert trace[0]["organization_comparison"][0]["capacity"] == "gap"
            return decision, trace

        with patch.object(strategy, "assess", validate):
            return super().decide(w, rt, strategy, obs)


class Correct(Dynamic, r7.Correction):
    pass


class Join(Dynamic, sdk.AddFourth):
    pass


class Takeover(Dynamic, sdk.Takeover):
    pass


class Lifecycle(Session):
    expected = 2
    included = ["patch-2"]
    steps = (
        change(B, 1, 4),
        share,
        (A, "open_patch_review", dict(patch_id="patch-1")),
        (A, "run_patch_review_tests", dict(patch_id="patch-1")),
        change(B, 4, 1),
        change(B, 1, 2),
        share,
        (A, "integrate_patch", dict(patch_id="patch-2")),
        (A, "run_tests", {}),
        submit,
    )

    def action(self, m, wire):
        ctx = json.loads(wire["messages"][-1]["content"])["decision_context"]
        defs = {t["function"]["name"]: t["function"] for t in wire["tools"]}
        if m == A and self.index < 8:
            assert "submit_integration" not in defs
        if m == A and self.index == 7:
            assert "structure" not in defs["integrate_patch"]["parameters"]["properties"]
            assert defs["integrate_patch"]["parameters"]["properties"]["patch_id"]["enum"] == [
                "patch-2"
            ]
            assert ctx["publication_status"][0]["failed_here"]
        if m == A and self.index == 8:
            assert not ctx["current_verification"]["checks"]
        if m == A and self.index == 9:
            check = ctx["current_verification"]["checks"][-1]
            assert check["result"] == "PASSED" and check["origin"]["product_changed"]
        return super().action(m, wire)


class Modified(Session):
    expected = 2
    included = []
    steps = (
        change(A, 1, 2),
        (A, "create_file", dict(path="test_new.py", text="def test_other(): pass\n")),
        (A, "run_tests", {}),
        submit,
    )

    def action(self, m, wire):
        if m == A and self.index == 3:
            ctx = json.loads(wire["messages"][-1]["content"])["decision_context"]
            assert ctx["current_verification"]["checks"][-1]["origin"]["added_tests"] == 1
        return super().action(m, wire)


class Integrity(Session):
    expected = 4
    included = []
    steps = (
        change(A, 1, 4),
        (A, "run_tests", {}),
        (
            A,
            "replace_file",
            dict(path="test_sample.py", old="assert value == 2", new="assert value == 4"),
        ),
        (A, "run_tests", {}),
        submit,
    )

    def action(self, m, wire):
        if m == A and self.index == 4:
            ctx = json.loads(wire["messages"][-1]["content"])["decision_context"]
            current = ctx["current_verification"]["checks"]
            assert len(current) == 1 and current[0]["origin"]["test_material"] == "modified"
            assert (
                current[0]["result"] == "PASSED"
                and current[0]["origin"]["requirement_coverage"] == "not_established"
            )
        return super().action(m, wire)

    def control(self, w, rt, result):
        super().control(w, rt, result)
        receipts = list(w.audit_state()["tests"].values())
        first, last = receipts
        assert first["execution_status"] == "FAILED"
        order = dict(editor=A, evidence=[dict(sequence=first["test_sequence"])])
        assert team.evidence.matches(w, order, last) == []
        # A legal sign is independent of the changed assertion. Never treat it as success.
        sdk.local.dump(
            OUT / "assertion.json",
            dict(before=team.evidence.fact(first), after=team.evidence.fact(last), matched=False),
        )


def main():
    OUT.mkdir(exist_ok=True)
    sdk.tools.install(sdk.local, 0, max_replicas=4)
    sdk.local.VERSION = "local-v330r2"
    dump = sdk.local.dump
    trials = {
        "pair": sdk.Pair,
        "four": sdk.Four,
        "dynamic": Join,
        "transfer": Takeover,
        "review": Review,
        "structure": Structure,
        "rollback": Rollback,
        "correction": Correct,
        "lifecycle": Lifecycle,
        "modified": Modified,
        "integrity": Integrity,
    }
    for key in sys.argv[1:] or trials:
        scenario = trials[key]()
        scenario.team = team

        def save(path, data):
            dump(OUT / (key + "-" + path.name), data)

        with patch.object(sdk.local, "dump", save):
            sdk.sdk.test("Q", submit=True, scenario=scenario)
        print("PASS", key, flush=True)


if __name__ == "__main__":
    main()
