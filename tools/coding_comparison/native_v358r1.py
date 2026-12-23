"""Fresh matched repeat. No generation or scoring identity is shared with v358."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import native_v358 as old  # noqa: E402

HERE = Path(__file__).resolve()
ART = old.ART.parent / "local-v358r1"


def freeze():
    from proworksim_coding.structured import SYSTEM

    ART.mkdir(exist_ok=True)
    for phase in ("a", "b"):
        src = old.AMENDED / (phase + ".json")
        plan = old.read(src)
        out = ART / src.name
        if out.exists():
            raise FileExistsError(out)
        plan.update(
            profile="v358r1" + phase,
            inherited=[],
            repeated_from=old.digest(src),
            delivery_guard=True,
            experiment="Fresh matched repeat after interface and runtime repairs",
        )
        plan["policy"]["system"] = SYSTEM
        paths = [old.CODE / name for name in plan["files"]]
        paths.extend(
            [
                HERE,
                HERE.with_name("native_v358r1b.py"),
                HERE.with_name("check_v358r1.py"),
                HERE.with_name("replay_v358r1.py"),
                src,
                ART / "sdk.json",
                ART / "replay.json",
            ]
        )
        plan["files"] = {str(p.relative_to(old.CODE)): old.digest(p) for p in paths}
        old.write(out, plan)
        print(plan["profile"], len(plan["jobs"]))


def main(k, entry, op, *args):
    if op == "freeze":
        return freeze()
    old.main(k, entry, op, *args, repeat_dir=ART)


if __name__ == "__main__":
    main("a", HERE, *sys.argv[1:])
