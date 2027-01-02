"""One-shot, non-GPU handoff from the historical probe to the offline writer."""

import os
from pathlib import Path
import json
import subprocess
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2] / "ProWorkSim"
A = ROOT / "runs/local-v387a1"
H = ROOT / "runs/local-v387h"
OUT = HERE.parents[1] / "artifacts/local-v387"
assert os.getuid() and Path.cwd().resolve() == ROOT.resolve()
for _ in range(165):
    if any((d / k).exists() for d, k in [(A, "PAUSE"), (A, "released"), (H, "PAUSE")]):
        break
    if (H / "released").exists() and (OUT / "probe-results.json").exists():
        rows = json.loads((OUT / "probe-results.json").read_bytes())
        assert len(rows) == 14 and all(x.get("response") for x in rows)
        results = [json.loads(line) for line in (H / "progress.jsonl").read_text().splitlines()]
        assert sum(x["event"] == "generate_end" and x["rc"] == 0 for x in results) == 14
        assert any(x["event"] == "released" for x in results)
        subprocess.run(["/usr/bin/python3", str(HERE / "writer_v387.py"), "launch"], check=True)
        break
    time.sleep(15)
else:
    raise TimeoutError("No automatic retry")
