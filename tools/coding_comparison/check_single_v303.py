"""Run the same v302 SDK workflow from a native one-member world through submission."""

from pathlib import Path
from tempfile import TemporaryDirectory
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_lifecycle_v301 import fixture, pilot, sdk
from proworksim import software_single_v303 as finish
from prepare_lifecycle_v301 import ROOT, save


def run():
    actions = iter(
        [
            ("run_tests", {}),
            ("begin_work", {"task_id": "work_root"}),
            ("write_file", {"path": "sample.py", "text": "value = 2\n"}),
            ("run_tests", {}),
            ("submit_integration", {}),
        ]
    )

    def decide(member, wire):
        assert member == finish.shared.SIGNER
        return next(actions)

    def check(w, rt, directory):
        assert w.live_members() == list(rt.policies) == [finish.shared.SIGNER]
        step = rt.step

        def checked_step():
            event = step()
            if "decision" not in event:
                raise RuntimeError(str(event)[:2000])
            return event

        rt.step = checked_step
        return sdk(w, rt, directory)

    with TemporaryDirectory() as directory:
        result = pilot.clone_function(
            fixture.exercise, {**vars(fixture), "install": finish.install}
        )(
            Path(directory),
            organization_id="S1",
            execution_factory=finish.Execution,
            graph_control=check,
            scripted_action=decide,
        )
    save(
        ROOT / "artifacts/osa-verification-duty-v303/single-sdk.json",
        dict(provider_calls=0, members=[finish.shared.SIGNER], actions=result),
    )


if __name__ == "__main__":
    run()
