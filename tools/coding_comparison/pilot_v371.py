"""One temporary 9B replica for extraction. No task scorer and no calls to paid services."""

import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from native_v370 import P, r  # noqa: E402
from lessons_v371 import ART, generate  # noqa: E402

os.umask(0o077)
op, batch, *args = sys.argv[1:]
if op in ("pilot", "G1"):
    batch, op = op, batch
assert os.getuid() and batch in ("pilot", "G1")
r.configure("v371pilot" if batch == "pilot" else "v371e1", HERE)
P.ROOT = P.host.ROOT = r.DATA
P.RUN = r.base.RUN
ipc = r.DATA / ("runs/q71" + batch[0])
P.entry = lambda: [str(HERE), batch]
# P.entry places shared arguments before the action, so handle them here.
if op == "launch":
    ipc.mkdir()
    (ipc / "local-v353").symlink_to(P.WORK, target_is_directory=True)
    P.WORK.mkdir(mode=0o700)
    print(
        P.host.unit_start(
            P.UNIT + ".service", ["/usr/bin/python3", str(HERE), "queue", batch], 450, 16, 18000
        )
    )
elif op == "queue":
    P.queue(
        {"jobs": [(batch, "9B")]},
        decision_summary=lambda plan: None,
        admission=r.admit,
        capacity_check=r.capacity,
        lifetime=17500,
        max_cards=1,
    )
elif op == "serve":
    P.resources.WORK = ipc / "local-v326r1"
    r.serve("v353", *args, probe_timeout=60)
elif op == "generate":
    assert args == [batch, "9B", "0"]
    generate(ART / batch, P.WORK / "generation", P.WORK / "runtime-Q-0/inference.sock")
else:
    raise ValueError(op)
