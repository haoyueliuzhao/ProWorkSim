"""Start the already-admitted recovery using the same imports in isolated children."""

import os
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
import recover_v339 as recovery

if __name__ == "__main__":
    os.umask(0o077)
    if not os.getuid():
        raise RuntimeError("ordinary user only")
    pilot = recovery.pilot
    home = recovery.HOME
    config = pilot.read(recovery.PLAN)
    assert config["source"] == pilot.digest(recovery.HERE) and config["original"] == pilot.digest(
        pilot.PLAN
    )
    if sys.argv[1] in {"serve", "generate", "score"}:
        runpy.run_path(str(recovery.HERE), run_name="__main__")
    elif sys.argv[1] in {"restart", "queue"}:
        recovery.configure()
        pilot.HERE = HERE
        assert all(pilot.digest(pilot.ROOT / p) == v for p, v in recovery.PROTOCOL["files"].items())
        cases = pilot.read(home / "admitted.json")
        assert cases == recovery.eligible() and cases
        assert not list((home / "generation").iterdir()) and not list(home.glob("runtime-Q-*"))
        if sys.argv[1] == "restart":
            log = [
                pilot.json.loads(line)["event"]
                for line in (home / "progress.jsonl").read_text().splitlines()
            ]
            assert log[-1] == "finished" and not set(log) & {"ready", "generate", "score"}
            saved = home / "module-import-preflight"
            saved.mkdir()
            for name in ("PAUSE", "summary.json", "progress.jsonl"):
                (home / name).rename(saved / name)
            print(
                pilot.host.unit_start(
                    pilot.UNIT + ".service",
                    ["/usr/bin/python3", str(HERE), "queue"],
                    1800,
                    96,
                    43200,
                )
            )
        else:
            pilot.queue(dict(jobs=[[t, "O"] for t in cases]))
    else:
        raise ValueError(sys.argv[1:])
