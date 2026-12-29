"""Local-only reflector and matched generators. Stages are disjoint one-shot queues."""

import os
from pathlib import Path
import sys
import random
import json

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from native_v370 import P, r  # noqa: E402
from lessons_v371 import PROMPT  # noqa: E402

ART = r.CODE / "artifacts/local-v372"
PROFILES = ["P0", "PA", "P9"]


def seal(batch):
    paths = [HERE, ART / "input.json", ART / "reflection.txt"]
    jobs = [["feedback", "P9"]]
    if batch == "gen":
        (ART / "P0.txt").write_text(PROMPT)
        paths.extend(ART / f"{tag}.txt" for tag in PROFILES)
        paths.extend((ART / "packets").glob("T*.json"))
        keys = sorted(r.read(ART / "packets/index.json"))
        assert len(keys) == 30 and all((ART / f"{tag}.txt").read_text().strip() for tag in PROFILES)
        rng = random.Random(37201)
        jobs = []
        for k in keys:
            seq = PROFILES.copy()
            rng.shuffle(seq)
            jobs.extend([[k, tag] for tag in seq])
    return dict(
        jobs=jobs,
        seed=37201,
        max_tokens=16384,
        inputs={str(f.relative_to(r.CODE)): r.digest(f) for f in paths},
    )


def main(batch, op, *args):
    assert os.getuid() and batch in ["reflect", "gen"]
    os.umask(0o077)
    short = "r" if batch == "reflect" else "h"
    r.configure("v372" + short, HERE)
    P.ROOT = P.host.ROOT = r.DATA
    P.RUN = r.base.RUN
    ipc = r.DATA / ("runs/q72" + short)
    assert len(os.fsencode(ipc / "local-v353/runtime-Q-0" / ("x" * 36))) <= 107
    P.entry = lambda: [str(HERE), batch]
    plan = ART / (batch + ".json")
    if op == "launch":
        assert not plan.exists() and not P.WORK.exists()
        sealed = seal(batch)
        if batch == "gen":
            prior = r.read(ART / "prelaunch-gen.json")
            assert not (P.CACHE / "local-v372g/generation").exists()
            assert prior["jobs"] == sealed["jobs"]
            assert all(
                sealed["inputs"][k] == h
                for k, h in prior["inputs"].items()
                if k.endswith((".json", ".txt"))
            )
        r.write(plan, sealed)
        ipc.mkdir()
        (ipc / "local-v353").symlink_to(P.WORK, target_is_directory=True)
        P.WORK.mkdir(mode=0o700)
        (r.DATA / "runs" / P.LABEL).symlink_to(P.WORK, target_is_directory=True)
        print(
            P.host.unit_start(
                P.UNIT + ".service", ["/usr/bin/python3", str(HERE), batch, "queue"], 550, 22, 18000
            )
        )
        return
    p = r.read(plan)
    assert all(r.digest(r.CODE / k) == v for k, v in p["inputs"].items())
    if op == "queue":
        P.queue(
            p,
            decision_summary=lambda plan: None,
            admission=lambda slots: r.admit(slots)[:2],
            capacity_check=r.capacity,
            lifetime=17500,
            max_cards=1 if batch == "reflect" else 5,
        )
        return
    if op == "serve":
        P.resources.WORK = ipc / "local-v326r1"
        return r.serve("v353", *args, probe_timeout=60)
    key, tag, slot = args
    assert op == "generate" and [key, tag] in p["jobs"]
    d = P.WORK / "generation" / tag / key
    d.mkdir(parents=True)
    model = r.Local(P.WORK / f"runtime-Q-{slot}/inference.sock", d, 131072, seed=p["seed"])
    if batch == "reflect":
        prompt = (ART / "reflection.txt").read_text()
        user = (ART / "input.json").read_text()
    else:
        prompt = (ART / "P0.txt").read_text()
        if tag != "P0":
            prompt += "\n" + (ART / (tag + ".txt")).read_text().strip()
        user = (ART / "packets" / (key + ".json")).read_text()
    ans = model(
        batch,
        dict(
            messages=[dict(role="system", content=prompt), dict(role="user", content=user)],
            max_tokens=p["max_tokens"],
        ),
    )
    x = ans["choices"][0]
    body = (x["message"].get("content") or "").strip()
    item = dict(request=ans["id"], usage=ans["usage"], finish=x["finish_reason"])
    if batch == "reflect":
        if body and x["finish_reason"] == "stop":
            (ART / "P9.txt").write_text(body + "\n")
    else:
        try:
            item["card"] = json.loads(body.removeprefix("```json").removesuffix("```").strip())
        except ValueError:
            item["card"] = None
    r.write(d / "summary.json", item)


if __name__ == "__main__":
    main(*sys.argv[1:])
