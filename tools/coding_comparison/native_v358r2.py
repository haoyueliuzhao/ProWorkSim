"""Matched v358r2 repeat with independent namespaces and a shared worker policy."""

from pathlib import Path
import sys

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
import native_v358 as runner  # noqa: E402

ART = runner.CODE / "artifacts/local-v358r2"
PREVIOUS = ART.parent / "local-v358r1"


def freeze():
    from proworksim_coding import structured as policy

    for receipt in ("sdk.json", "sdk-revise.json"):
        control = runner.read(ART / receipt)
        if not control["scripted"] or set(control["assertions"]) != {
            "osa_equal_outcomes",
            "osa_claim",
            "private_start",
            "challenge_exact_snapshot",
            "owner_claim",
        }:
            raise ValueError("Missing SDK control")
    for phase in ("a", "b"):
        source = PREVIOUS / f"{phase}.json"
        out = ART / source.name
        if out.exists():
            raise FileExistsError(out)
        plan = runner.read(source)
        if (
            plan["api"]
            or plan["cn"]
            or plan["experience"]
            or plan["inherited"]
            or plan["max_cards"] != 5
            or plan["team_tokens"] != 5_000_000
            or not plan["delivery_guard"]
            or not plan["thinking"]
        ):
            raise ValueError("unexpected parent configuration")
        if (
            set(map(tuple, plan["jobs"])) != {(i, a) for i in plan["tasks"] for a in plan["arms"]}
            or len(plan["jobs"]) != {"a": 10, "b": 12}[phase]
        ):
            raise ValueError("panel drift")
        changed = {
            name for name, h in plan["files"].items() if runner.digest(runner.CODE / name) != h
        }
        if changed - {
            "src/proworksim_coding/structured.py",
            "tools/coding_comparison/native_v358.py",
        }:
            raise ValueError(changed)
        inputs = [runner.CODE / name for name in plan["files"]]
        inputs.extend(
            [
                source,
                HERE,
                HERE.with_name("native_v358r2b.py"),
                HERE.with_name("check_v358r2.py"),
                HERE.with_name("replay_v358r2.py"),
                runner.CODE / "src/proworksim_coding/review_focus.py",
                ART / "sdk.json",
                ART / "sdk-revise.json",
                ART / "replay.json",
            ]
        )
        plan.update(
            profile=f"v358r2{phase}",
            repeated_from=runner.digest(source),
            experiment="Matched development repeat. Same cases and seed. No additional experience, no automatic resampling.",
            files={str(p.relative_to(runner.CODE)): runner.digest(p) for p in inputs},
        )
        plan["arms"]["D"] = "v358r2 structured OSA with version-specific review"
        if phase == "b":
            plan["arms"]["F"] = "fixed pair with the same candidate challenge as D"
        plan["policy"].update(
            system=policy.SYSTEM,
            first=policy.FIRST,
            partner=policy.PARTNER,
            owner=policy.OWNER,
            challenge=policy.CHALLENGE,
        )
        runner.write(out, plan)
        print(plan["profile"], len(plan["jobs"]), plan["arms"])


def main(phase, entry, op, *args):
    if op == "freeze":
        return freeze()
    return runner.main(phase, entry, op, *args, repeat_dir=ART)


if __name__ == "__main__":
    main("a", HERE, *sys.argv[1:])
