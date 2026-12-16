"""Eight complete S/K/I/D blocks; keep natural, pre-activation SDK boundaries for v328."""

import sys
import shutil
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_local_v323 import configure, main
from run_local_v326 import fixed

VERSION = "v327"


def capture(parent, trail, seed, limit, old):
    from proworksim import software_sdk_resume_v203_3_4 as sdk

    class WithBoundaries(parent):
        def before_activation(self, prepared, rt, facts, state, proposal, osa_tokens, policy):
            # Observe only an actual legal alternative selected by the live policy.
            key = proposal.get("choice")
            if key not in state["candidates"]:
                return
            root = self.native_out / "natural-boundaries"
            path = root / str(rt.opportunities)
            try:
                workload = facts.get("trigger", {}).get("workload", {})
                hint = "blocked" if workload.get("blocked") or workload.get("pending") else "other"
                if (root / (hint + ".json")).exists() or shutil.disk_usage(
                    self.native_out
                ).free < 160 * 1024**3:
                    return
                after = policy.public_state(self.w, rt, facts, "O-DYNAMIC")
                if after["candidates"].get(key) != state["candidates"][key]:
                    raise ValueError("Choice no longer available at post-decision budget")
                ctrl = self.checkpoint_state(facts)
                ctrl.update(
                    organization_fit=sdk.original.json_attrs(self.fit),
                    observer=sdk.original.fields(
                        self, ("history", "latest", "announced", "events", "cues")
                    ),
                    world=sdk.original.fields(
                        self.w,
                        ("projections", "last_public_refusal", "pages", "queries", "last_repeat"),
                    ),
                    trail=sdk.original.fields(trail, ("latest", "public", "ada_candidates")),
                )
                proof = sdk.save(prepared, rt, path / "checkpoint", control_state=ctrl)
                old.freeze_file(path / "selected-proposal.json", proposal)
                old.freeze_file(path / "resume-state.json", after)
                old.freeze_file(
                    path / "eligibility.json", dict(**facts, prefix_osa_tokens=osa_tokens)
                )
                old.freeze_file(
                    root / (hint + ".json"),
                    dict(
                        step=rt.opportunities,
                        checkpoint=proof["identity"],
                        prefix=proof["prefix_tokens"],
                        opening=seed["tokens"],
                        osa=osa_tokens,
                        remaining=limit - osa_tokens - proof["prefix_tokens"],
                        candidate=key,
                        graph_hash=old.identity(after["organization_graph"]),
                        screening_hint=hint,
                        qualification="Review effective change, progress, alternatives and restore equality before branching.",
                    ),
                )
            except Exception as exc:
                # Optional archival must never change the actual organization decision.
                try:
                    old.save(path / "capture-error.json", dict(reason=repr(exc)[:500]))
                except OSError:
                    pass

    return WithBoundaries


def pilot_protocol(p, run, intake, team, profile, count):
    import proworksim.software_sdk_resume_v203_3_2 as cp
    import proworksim.software_sdk_resume_v203_3_4 as restore

    p.update(
        mode="BF16 thinking",
        sampling="Qwen native thinking and qwen3 parser for all roles, one tool per action.",
        thinking=dict(
            enable_thinking=True,
            roles=["worker", "condenser", "opening", "osa"],
            reasoning_parser="qwen3",
        ),
        design="Eight fresh development tasks. S solo, K fixed pair, I and D share one locked initial plan. Only D can reassess. Common independent worker protocol for K/I/D. No experience, training or C/N.",
        primary="Correct delivery D vs S and D vs I over all eight tasks. Also code, I vs K, D vs K. Never select on outcome.",
        diagnostics="Team logical and physical token usage, time to earliest retained product edit in a resolved candidate (proxy only), independent evidence, adoption, repeated transfers and version-specific verification. No hidden interim checks.",
        controls_policy="Gold true, empty false on all tasks; no retries of model calls based on results.",
        candidate_cuts="First natural selected change with pending/blocked work, and first other selected change per D. Hints only. Review before v328. No artificial intervention.",
        gpu_memory_fraction=profile.FRACTIONS[VERSION],
        minimum_kv_tokens=profile.MIN_CACHE,
        strata=intake.STRATA,
        opening_max_tokens=4096,
        mid_max_tokens=4096,
        concurrency="min(4, measured KV tokens // 131072) per replica",
    )
    if sys.argv[1] not in ("freeze", "verify"):
        sizes = run.old.read(profile.folder(VERSION) / "capacity.json")
        assert len(sizes) == count
        p.update(kv_tokens=sizes, workers_by_replica=profile.concurrency(sizes))
    for f in [
        Path(__file__),
        Path(run.entry).with_name("run_local_v323.py"),
        Path(run.entry).with_name("run_local_v326.py"),
        run.ART / "replay.json",
        run.ART / "sdk-Q.json",
        run.ART / "panel.json",
        *[
            Path(m.__file__)
            for m in (
                cp,
                restore,
                profile,
                team.prev,
                team.prior,
                team.integrity,
                team.prev.evidence,
                run.b.ctx,
                run.b.ctx.previous,
            )
        ],
        *[
            Path(__file__).with_name(n + ".py")
            for n in (
                "monitor_local_v324",
                "queue_local_v326",
                "check_thinking_v326",
                "report_local_v318",
            )
        ],
        run.local.ROOT / "tools/run_dynamic_panel_v248.py",
    ]:
        p["sources"][f.name] = run.old.digest(f)
    assert run.old.read(run.ART / "sdk-Q.json")["submission_checked"]
    return p


if __name__ == "__main__":
    if sys.argv[1] in ("freeze", "verify"):
        run = configure(VERSION)
        path = run.ART / "preregistration.json"
        spec = fixed(run)
        if sys.argv[1] == "freeze":
            run.old.freeze_file(path, spec)
        elif run.old.read(path) != spec:
            raise ValueError("Panel changed before launch")
    else:
        main(VERSION)
