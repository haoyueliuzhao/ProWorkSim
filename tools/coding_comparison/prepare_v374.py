"""New issues only. Keep G4/G5 sealed. Separate benchmark gates."""

import sys, json, os, hashlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prepare_v371 as v
from prepare_v371 import base, read

HERE = Path(__file__).resolve()
ART = v.ART.parent / "local-v374"
PANEL = ART / "panel.json"
DATA = base.DATA / "runs/benchmark-intake-20261130"


def select():
    old = read(v.ART / "panel.json")
    names = old["spare"][2:]
    assert len(names) == 9 and not set(names).intersection(sum(old["groups"].values(), []))
    rows = [x for x in old["rows"] if x["instance_id"] in names]
    for x in rows:
        x["stratum"] = "verified"
    pro = {}
    for line in (DATA / "public/pro-v2-python/test.jsonl").read_text().splitlines():
        x = json.loads(line)
        pro.setdefault(x["repo"], []).append(x["instance_id"])

    def order(i):
        return hashlib.sha256(("v374/" + i).encode()).hexdigest()

    pro = {k: sorted(a, key=order) for k, a in sorted(pro.items())}
    ART.mkdir(exist_ok=True)
    with PANEL.open("x") as f:
        json.dump(dict(groups=dict(verified=names), rows=rows), f, indent=2)
    with (ART / "pro.json").open("x") as f:
        json.dump(dict(source="SWE-bench Pro V2", quota=5, order=pro), f, indent=2)
    print(names, [a[0] for a in pro.values()])


if __name__ == "__main__":
    os.umask(0o077)
    if sys.argv[1] == "select":
        select()
    else:
        v.HERE, v.ART, v.PANEL, v.LABEL = HERE, ART, PANEL, "local-v374-controls"
        if sys.argv[1] == "controls":
            v.controls(read(PANEL)["groups"]["verified"])
        elif sys.argv[1] == "grade":
            iid, k = sys.argv[2:]
            assert iid in read(PANEL)["groups"]["verified"] and k in ("gold", "empty")
            v.scorer().score(iid, k, v.LABEL, v.LABEL, frozen_panel=PANEL)
