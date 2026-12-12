"""Zero-provider SDK controls for the live comparison."""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_gain_v310_2 as run
from run_gain_v310_2 import old, r, live, ARMS, TASKS, DEST, PANEL, GEN
import check_adaptive_v309 as sdk_fixture
from check_live_fit_v310 import control


def check():
    panel = old.read(PANEL)
    from initial_budget_v266 import create, usage

    result = {}
    with TemporaryDirectory(dir=GEN) as tmp:
        cash = Path(tmp) / "local.sqlite"
        create(cash)
        for arm in [run.V + "-shared-opening", run.V + "-" + run.D]:
            row = panel["rows"][0]
            meter = run.Account(row, arm, 100000, path=cash, cash_limit=run.CAP, version=run.V)
            meter.reserve(meter.slot, arm, 2000)
            assert usage(row["instance_id"], arm, path=cash)["pending"]["tokens"] == 2000
            meter.http_error(arm)

    for row in panel["rows"]:
        pk = run.packet(row)
        r.validate_payload(run.start_wire(pk), {"activate_organization"})
        r.base.graph(pk)
    for arm in ARMS:
        with TemporaryDirectory(dir=GEN) as tmp:
            test_gen = Path(tmp)
            ep = test_gen / arm / TASKS[0] / "episode"
            ep.mkdir(parents=True)
            observer = old.bind(run.observer, GEN=test_gen)
            sdk = old.bind(
                sdk_fixture.sdk,
                TASKS=TASKS,
                r=SimpleNamespace(scope=run.scope, observer=observer, transport=r.transport),
                m=SimpleNamespace(
                    **{**vars(r.policy), "Strategy": live.Strategy, "legal_menu": live.legal_menu}
                ),
                ORG=SimpleNamespace(**{**vars(r.ORG), "workflow": run.workflow}),
            )
            result[arm] = sdk(arm, "none", control if arm == run.D else None)
            assert (ep / "gate.jsonl").exists()
    assert result[run.INITIAL]["opening"] == result[run.D]["opening"]
    assert all(sorted(result[x]["actual"]) == sorted(result[run.K]["actual"]) for x in ARMS)
    old.save(
        DEST / "checks.json",
        dict(
            passed=True,
            sources=run.sources(),
            panel=old.digest(PANEL),
            controls=result,
            api_calls=0,
            tests=[
                "isolated opening and worker reservations",
                "same worker tools",
                "shared opening",
                "unchanged no-op",
                "release active block",
                "targeted reviewer view",
                "public input binding",
            ],
        ),
    )
    print("passed", len(TASKS), ARMS)


if __name__ == "__main__":
    check()
