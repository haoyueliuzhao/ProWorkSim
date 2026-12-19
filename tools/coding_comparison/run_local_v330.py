"""Eight fixed public tasks. v330 S/K/I first, then v331 D with the locked I seed."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_local_v323 import configure, main
from run_local_v326 import fixed

VERSION = "v330"


def pilot_protocol(p, run, intake, team, profile, count):
    edition = p["version"].removeprefix("osa-local-")
    p.update(
        stages=[["Q-S", "Q-K", "Q-I"], ["Q-D"]],
        mode="BF16 thinking",
        sampling="One local Qwen per call. OpenHands default tool choice for S, one required function for K/I/D. Thinking and qwen3 parser. No selection on outcomes.",
        thinking=dict(
            enable_thinking=True,
            reasoning_parser="qwen3",
            roles=["worker", "condenser", "opening", "osa"],
        ),
        design="OpenHands-Single S, fixed pair K, OSA opening I. v331 dynamic D reuses I seed on same eight tasks; no new tasks credited. v332 observe public evidence, real mismatch and adoption. No training, C/N, experience or paid inference.",
        primary="Official code I-S, I-K, D-S, D-I. Project delivery only for K/I/D. Also D-K, actual tokens per task and per correct delivery, time, opening fallback, availability, response, receipts and adoption.",
        opening_max_tokens=4096,
        mid_max_tokens=4096,
        worker_range=[2, 4],
        strata=intake.STRATA,
        gpu_memory_fraction=profile.FRACTIONS[edition],
        minimum_kv_tokens=profile.MIN_CACHE,
        control_policy="All original gold/empty controls qualified. Technical errors isolated. Preserve all closed branches and all unknowns.",
    )
    if sys.argv[1] not in ("freeze", "verify"):
        sizes = run.old.read(profile.folder(edition) / "capacity.json")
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
        Path(team.__file__).with_name(name + ".py")
        for name in (
            "software_coding_world",
            "software_coding_work",
            "software_coding_catalog",
            "software_coding_observation",
            "software_candidate_finish",
            "software_benchmark_world_v054",
            "world_core",
        )
    )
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
    if edition in ("v331", "v333", "v333r1", "v333r3", "v333r4", "v333r5"):
        from run_local_v331 import plan
        return plan(p, run, team, files)
    if edition == "v330r2":
        controls = run.ART.with_name("worker-feedback-r1")
        native = run.old.read(controls / "native.json")
        assert native["dispatcher"] == p["version"]
        assert native["stop"] == "finished" and native["exported_files"] == 1
        assert native["budget_stop"] == "budget_boundary" and native["budget_tokens"] == 0
        p["worker_range_by_group"] = {"Q-S": [1, 1], "Q-K": [2, 2], "Q-I": [2, 4], "Q-D": [2, 4]}
        p.pop("worker_range")
        p["managed_summary_events"] = p.pop("summary_events")
        p["native_condenser"] = "get_default_condenser"
        p["sources"]["check_native_local.py"] = run.old.digest(
            Path(__file__).with_name("check_native_local.py")
        )
        team_controls = run.ART.with_name(team.coding.VERSION)
        p["mid_length_retry_max_tokens"] = team.policy.retry_tokens("organization_repair", "length")
        assert run.old.read(team_controls / "dynamic-mid-join.json")["close"] == 4
        files.extend([
            team_controls / "dynamic-mid-join.json",
            Path(team.policy.__file__),
            Path(__file__).with_name("verified_test_integrity.py"),
            Path(__file__).with_name("score_verified25.py"),
            Path(__file__).with_name("run_local_v318.py"),
        ])
        p["managed_interface"] = team.coding.VERSION
        p["registered_worker_tools"] = sorted(team.coding.WORKER_TOOLS)
        assert (
            run.old.read(team_controls / "pair-merged.json")["sdk_registered"]
            == p["registered_worker_tools"]
        )
        assert run.old.read(team_controls / "pair-sdk-Q.json")["submission_checked"]
        assert run.old.read(team_controls / "four-sdk-Q.json")["submission_checked"]
        assert run.old.read(team_controls / "four-roster.json")["close"] == 4
        files.extend(
            [
                Path(team.coding.__file__),
                run.ART.parents[1] / "src/proworksim/harness_port.py",
                Path(__file__).with_name("check_coding_surface.py"),
                Path(__file__).with_name("replay_coding_surface.py"),
            ]
        )
        files.extend(
            team_controls / f
            for f in ("pair-merged.json", "pair-sdk-Q.json", "four-roster.json", "four-sdk-Q.json")
        )
        files.extend(
            [
                Path(run.entry),
                intake.PANEL,
                Path(__file__).with_name("observe_local_v332.py"),
                run.ART.parents[1] / "tools/run_managed_coding.py",
            ]
        )
        # The installed editable SDK is also a dependency of the native comparison.
        site = (
            run.ART.parents[1]
            / "runs/benchmark-intake-20261130/venvs/asyncode-sdk/lib/python3.12/site-packages"
        )
        p["native_packages"] = {
            name: run.old.digest(site / f"openhands_{name}-1.29.2.dist-info/METADATA")
            for name in ("sdk", "tools", "workspace")
        }
        p["native_sdk_version"] = "1.29.2"
        files.append(controls / "native.json")
        p["design"] = (
            "Same eight development tasks as v330. S uses native OpenHands without project "
            "instructions. K/I/D share the simplified coding interface. D reuses I opening. "
            "Compare official code across systems, project delivery within K/I/D only."
        )
        p["native_tools"] = ["terminal", "file_editor", "task_tracker", "finish", "think"]
        assert native["scripted"][0]["tools"] == p["native_tools"]
        for f in files:
            p["sources"][f.name] = run.old.digest(f)
        return p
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
