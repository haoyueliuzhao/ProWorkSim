"""Environment-only pilot. Use cached project images, none are passed to the OSA replay."""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from inputs_v381 import ART, read, fixed
from intake_v376 import TASKS, pro
from verifier_v376 import grade


def verify(pair):
    k, row = pair
    iid = read(ART.parent / "local-v376/catalog.json")["rows"][row["row"]]["iid"]
    path = pro.LOGS / "v381" / iid
    # Explicit cache lookup: do not implicitly download unreviewed images.
    info = json.loads(pro.docker("image", "inspect", pro.MIRROR + iid))[0]
    assert not info["Config"].get("Volumes") and info["Config"]["WorkingDir"] in (
        "/app",
        "/testbed",
    )
    opts = dict(actor_image=info["Id"], bounded_go=True)

    def check(label, patch):
        d = path / label
        if (d / "result.json").exists():
            return read(d / "result.json")
        return grade(iid, opts, patch, d)

    raw = (TASKS / iid / "solution/gold_patch.diff").read_bytes()
    g = check("gold", raw)
    opts.update(actor_head=g["actor_head"], base_tree=g["base_tree"])
    blank = check("empty", b"")
    repeated = check("repeat_gold", raw)
    repeatable = all(
        g[item] == repeated[item]
        for item in (
            "actor_head",
            "base_tree",
            "resolved",
            "parsed",
            "fail_to_pass",
            "pass_to_pass",
            "patch_sha256",
        )
    )
    result = dict(
        row=row["row"],
        image=info["Id"],
        gold=g,
        empty=blank,
        repeated_gold=repeated,
        repeatable=repeatable,
        gate=bool(
            repeatable
            and g["resolved"]
            and blank["parsed"]
            and not blank["resolved"]
            and blank["fail_to_pass"]["missing"]
            and blank["pass_to_pass"]["total"]
            and not blank["pass_to_pass"]["missing"]
        ),
    )
    fixed(ART / f"control-{k}.json", result)
    print(k, result["gate"], repeatable, g["resolved"], blank["resolved"], flush=True)


if __name__ == "__main__":
    assert os.getuid()
    os.umask(0o077)
    panel = read(ART / "shortlist.json")
    with ThreadPoolExecutor(2) as workers:
        list(workers.map(verify, [(k, panel[k]) for k in ("C21", "C22", "C25")]))
