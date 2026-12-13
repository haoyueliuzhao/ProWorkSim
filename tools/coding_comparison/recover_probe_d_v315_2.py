"""Independent transport-only replacement for the single 522, with no tool execution."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import probe_d_v315_2 as probe


def main():
    old = probe.old
    plan = old.read(probe.PLAN)
    if (
        old.digest(Path(probe.__file__)) != plan["implementation"]
        or old.digest(Path(probe.mid.__file__)) != plan["revision"]
    ):
        raise ValueError("Changed input")
    (original,) = [r for r in old.read(probe.RESULT)["rows"] if r["status"] == "technical_unknown"]
    t, s = original["task"], original["step"]
    (error,) = (probe.ROOT / t / str(s) / "organization/api").glob("*/error.json")
    info = old.read(error)
    if info["http_status"] != 522 or info["response_bytes"] or "settled" in original["usage"]:
        raise ValueError("Only an empty HTTP 522 can be replaced")
    (row,) = [r for r in plan["rows"] if (r["task"], r["step"]) == (t, s)]
    one = old.bind(probe.one, V=probe.V + "-522", ROOT=probe.ROOT.with_name("matched-522"))
    replacement = one(row)
    old.save(
        probe.batch.DEST / "matched-recovery.json",
        dict(original=original, http_status=522, independent=replacement),
    )
    print(replacement)


if __name__ == "__main__":
    main()
