"""Paired offline extraction on a disjoint pair of GPU slots."""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from offline_v375 import ART, r, P, PROMPT


def main(op, *args):
    assert os.getuid()
    os.umask(0o077)
    r.configure("v375e", HERE)
    P.ROOT = P.host.ROOT = r.DATA
    P.RUN = r.base.RUN
    ipc = r.DATA / "runs/q75e"
    P.entry = lambda: [str(HERE)]
    plan = ART / "paired.json"
    p = r.read(plan)
    assert all(r.digest(r.CODE / k) == v for k, v in p["inputs"].items())
    seal = ART / "extract.json"
    if op == "launch":
        assert not P.WORK.exists() and not seal.exists()
        answer = r.read(r.DATA / "runs/local-v375h/generation/P9/feedback/summary.json")
        assert answer["finish"] == "stop" and 80 < len(answer["addendum"].split()) < 250
        r.write(ART / "reflection.json", answer)
        # Card-to-card duplicate checks belong to the curator which can see all cards.
        (ART / "E1.txt").write_text(
            answer["addendum"]
            + "\nYou see only one packet. Check repeats within this packet only. Cross-card duplicates are checked separately. Priorities apply only when the events support that trigger."
        )
        r.write(
            seal,
            {
                str(x.relative_to(r.CODE)): r.digest(x)
                for x in (plan, HERE, ART / "reflection.json", ART / "E1.txt")
            },
        )
        ipc.mkdir()
        (ipc / "local-v353").symlink_to(P.WORK, target_is_directory=True)
        P.WORK.mkdir(mode=0o700)
        (r.DATA / "runs" / P.LABEL).symlink_to(P.WORK, target_is_directory=True)
        return print(
            P.host.unit_start(
                P.UNIT + ".service", ["/usr/bin/python3", str(HERE), "queue"], 550, 22, 36000
            )
        )
    assert all(r.digest(r.CODE / k) == v for k, v in r.read(seal).items())
    if op == "queue":
        from native_v347 import devices

        def slots(units):
            v = devices(timeout=60)
            return sorted(
                ({6, 7} & v.keys()) - {u["card"] for u in units.values()}, key=lambda i: -v[i][0]
            )

        P.queue(
            p,
            decision_summary=lambda plan: None,
            admission=slots,
            capacity_check=r.capacity,
            lifetime=35500,
            max_cards=2,
        )
        (P.WORK / "released").touch()
    elif op == "serve":
        P.resources.WORK = ipc / "local-v326r1"
        return r.serve("v353", *args, probe_timeout=60)
    else:
        key, tag, slot = args
        assert op == "generate" and [key, tag] in p["jobs"]
        d = P.WORK / "generation" / tag / key
        d.mkdir(parents=True)
        model = r.Local(P.WORK / f"runtime-Q-{slot}/inference.sock", d, 131072, seed=p["seed"])
        prompt = PROMPT if tag == "E0" else PROMPT + "\n" + (ART / "E1.txt").read_text()
        user = (ART / "packets" / (key + ".json")).read_text()
        ans = model(
            "gen",
            dict(
                messages=[dict(role="system", content=prompt), dict(role="user", content=user)],
                max_tokens=p["max_tokens"],
            ),
        )
        x = ans["choices"][0]
        import json

        body = (x["message"].get("content") or "").strip()
        item = dict(request=ans["id"], usage=ans["usage"], finish=x["finish_reason"])
        try:
            item["card"] = json.loads(body.removeprefix("```json").removesuffix("```").strip())
        except ValueError:
            item["card"] = None
        r.write(d / "summary.json", item)


if __name__ == "__main__":
    main(*sys.argv[1:])
