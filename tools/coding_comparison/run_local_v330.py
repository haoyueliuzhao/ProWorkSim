"""Eight fixed public tasks. v330 S/K/I first, then v331 D with the locked I seed."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_local_v323 import configure, main
from run_local_v326 import fixed

VERSION = "v330"


def pilot_protocol(p, run, intake, team, profile, count):
    p.update(
        stages=[["Q-S", "Q-K", "Q-I"], ["Q-D"]],
        mode="BF16 thinking",
        sampling="One local Qwen per call. Required native function, thinking and qwen3 parser. No selection on outcomes.",
        thinking=dict(
            enable_thinking=True,
            reasoning_parser="qwen3",
            roles=["worker", "condenser", "opening", "osa"],
        ),
        design="v330 single S, fixed pair K, OSA opening I. v331 dynamic D reuses I seed on same eight tasks; no new tasks credited. v332 observe public evidence, real mismatch and adoption. No training, C/N, experience or paid inference.",
        primary="Correct delivery I-S, I-K, D-S, D-I. Also D-K, code, actual tokens per task and per correct delivery, time, opening fallback, availability, response, receipts and adoption.",
        opening_max_tokens=4096,
        mid_max_tokens=4096,
        worker_range=[2, 4],
        strata=intake.STRATA,
        gpu_memory_fraction=profile.FRACTIONS[VERSION],
        minimum_kv_tokens=profile.MIN_CACHE,
        control_policy="All original gold/empty controls qualified. Technical errors isolated. Preserve all closed branches and all unknowns.",
    )
    if sys.argv[1] not in ("freeze", "verify"):
        sizes = run.old.read(profile.folder(VERSION) / "capacity.json")
        assert len(sizes) == count
        p.update(kv_tokens=sizes, workers_by_replica=profile.concurrency(sizes))
    from proworksim import (
        software_context_builder_v230,
        software_membership_v247,
        software_role_baseline_runtime_v141,
    )

    files = [
        Path(m.__file__)
        for m in (
            software_context_builder_v230,
            profile,
            team.base,
            team.base.old,
            team.base.old.previous,
            team.base.old.base,
            team.planning,
            team.context,
            team.opening,
            team.graph,
            software_membership_v247,
            software_role_baseline_runtime_v141,
        )
    ]
    files.extend(
        [
            Path(__file__),
            *(
                Path(__file__).with_name(x + ".py")
                for x in (
                    "replay_local_v329",
                    "check_local_v329",
                    "run_local_v323",
                    "queue_local_v326",
                    "monitor_local_v324",
                    "check_thinking_v326",
                    "report_local_v318",
                    "run_local_v326",
                )
            ),
        ]
    )
    files.extend(
        run.ART / f for f in ("panel.json", "sdk-Q.json", "roster.json", "solo.json", "replay.json")
    )
    for f in files:
        p["sources"][f.name] = run.old.digest(f)
    assert run.old.read(run.ART / "sdk-Q.json")["submission_checked"]
    assert run.old.read(run.ART / "roster.json")["close"] == 4
    return p


if __name__ == "__main__":
    if sys.argv[1] in ("freeze", "verify"):
        run = configure(VERSION)
        plan = fixed(run)
        path = run.ART / "preregistration.json"
        if sys.argv[1] == "freeze":
            run.old.freeze_file(path, plan)
        elif run.old.read(path) != plan:
            raise ValueError("Configuration drift")
    else:
        main(VERSION)
