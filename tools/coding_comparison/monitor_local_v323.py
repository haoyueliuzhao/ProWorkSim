"""Sample this panel's test containers only. Mark CPU intervals as sampled, never impute gaps."""

import json
import re
import time
from pathlib import Path

ROOT = Path("/data1/proworksim-zhuxinrui/local318/v323")
GEN = ROOT / "generation"


def stat(cid):
    for path in (
        Path("/sys/fs/cgroup/system.slice") / ("docker-" + cid + ".scope") / "cpu.stat",
        Path("/sys/fs/cgroup/docker") / cid / "cpu.stat",
    ):
        if path.exists():
            return int(dict(s.split() for s in path.read_text().splitlines())["usage_usec"])
    return None


def probe():
    for path in GEN.glob("Q-?/*/episode/actor/created.json"):
        try:
            ep = path.parents[1]
            if (ep / "result.json").exists():
                continue
            cid = json.loads(path.read_bytes())["id"]
            if not re.fullmatch("[0-9a-f]{64}", cid):
                continue
            use = stat(cid)
            if use is None:
                continue
            for req in (ep / "public-test-rpc").glob("*/request.json"):
                if not req.with_name("response.json").exists():
                    yield dict(path=str(req.parent.relative_to(GEN)), ts=time.time(), cpu_us=use)
        except (ValueError, KeyError, OSError):
            continue


if __name__ == "__main__":
    with (ROOT / "test-cpu-samples.jsonl").open("a") as output:
        while not (GEN / "summary.json").exists():
            for record in probe():
                output.write(json.dumps(record) + "\n")
            output.flush()
            time.sleep(2)
