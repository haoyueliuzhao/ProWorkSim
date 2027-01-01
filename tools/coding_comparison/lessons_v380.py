"""R2.1 diagnostic, a single wave of G1 lesson writing. No benchmark jobs."""

from pathlib import Path
import sys, os, json, hashlib

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from native_v376 import P, r, slots, read


def main(op, *args):
    assert os.getuid()
    os.umask(0o077)
    r.configure("v380m", HERE)
    P.ROOT = P.host.ROOT = r.DATA
    P.RUN = r.base.RUN
    ipc = r.DATA / "runs/q80m"
    P.entry = lambda: [str(HERE)]
    cfg = read(r.CODE / "artifacts/local-v380/source.json")
    if op == "launch":
        assert not P.WORK.exists()
        ipc.mkdir()
        (ipc / "local-v353").symlink_to(P.WORK, target_is_directory=True)
        P.WORK.mkdir(mode=0o700)
        (r.DATA / "runs" / P.LABEL).symlink_to(P.WORK, target_is_directory=True)
        r.write(
            P.WORK / "binding.json",
            dict(
                script=r.digest(HERE), source=r.digest(r.CODE / "artifacts/local-v380/source.json")
            ),
        )
        return print(
            P.host.unit_start(
                P.UNIT + ".service", ["/usr/bin/python3", str(HERE), "queue"], 650, 24, 17000
            )
        )
    seal = read(P.WORK / "binding.json")
    assert seal["script"] == r.digest(HERE) and seal["source"] == r.digest(
        r.CODE / "artifacts/local-v380/source.json"
    )
    if op == "queue":
        P.queue(
            dict(jobs=[[k, "M9"] for k in cfg["cases"]]),
            decision_summary=lambda plan: None,
            admission=slots,
            capacity_check=r.capacity,
            lifetime=16500,
            max_cards=5,
        )
        (P.WORK / "released").touch()
    elif op == "serve":
        P.resources.WORK = ipc / "local-v326r1"
        return r.serve("v353", *args, probe_timeout=60)
    else:
        key, tag, slot = args
        assert op == "generate" and key in cfg["cases"] and tag == "M9"
        d = P.WORK / "generation" / tag / key
        d.mkdir(parents=True)
        user = json.dumps(
            read(r.CODE / f"runs/v380/inputs/{key}.json"),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        assert hashlib.sha256(user.encode()).hexdigest() == cfg["cases"][key]["projection"]
        model = r.Local(
            P.WORK / f"runtime-Q-{slot}/inference.sock",
            d,
            131072,
            model=cfg["model"],
            seed=cfg["seed"],
        )
        ans = model(
            "gen",
            dict(
                messages=[
                    dict(
                        role="system",
                        content=cfg["prompt"]
                        + "\nFormatting examples adapted from separate development cases. Choose your own observation label.\n"
                        + json.dumps(cfg["examples"], ensure_ascii=False),
                    ),
                    dict(role="user", content=user),
                ],
                max_tokens=cfg["cap"],
            ),
        )
        x = ans["choices"][0]
        body = (x["message"].get("content") or "").strip()
        item = dict(
            request=ans["id"],
            usage=ans["usage"],
            finish=x["finish_reason"],
            projection=cfg["cases"][key]["projection"],
        )
        try:
            item["card"] = json.loads(body.removeprefix("```json").removesuffix("```").strip())
        except ValueError:
            item.update(card=None, invalid=True)
        r.write(d / "summary.json", item)


if __name__ == "__main__":
    main(*sys.argv[1:])
