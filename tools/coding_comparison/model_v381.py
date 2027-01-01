"""v381 paired natural OSA calls. No benchmark jobs."""

from pathlib import Path
import sys, os, json, hashlib

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from native_v376 import P, r, slots, read


def main(op, *args):
    assert os.getuid()
    os.umask(0o077)
    r.configure("v381o", HERE)
    P.ROOT = P.host.ROOT = r.DATA
    P.RUN = r.base.RUN
    ipc = r.DATA / "runs/q81o"
    P.entry = lambda: [str(HERE)]
    cfg = read(r.CODE / "artifacts/local-v381/pairs.json")
    if op == "launch":
        assert (r.DATA / "runs/local-v381m/released").is_file() and not P.WORK.exists()
        ipc.mkdir()
        (ipc / "local-v353").symlink_to(P.WORK, target_is_directory=True)
        P.WORK.mkdir(mode=0o700)
        (r.DATA / "runs" / P.LABEL).symlink_to(P.WORK, target_is_directory=True)
        r.write(
            P.WORK / "binding.json",
            dict(
                script=r.digest(HERE), source=r.digest(r.CODE / "artifacts/local-v381/pairs.json")
            ),
        )
        return print(
            P.host.unit_start(
                P.UNIT + ".service", ["/usr/bin/python3", str(HERE), "queue"], 650, 24, 17000
            )
        )
    seal = read(P.WORK / "binding.json")
    assert seal["script"] == r.digest(HERE) and seal["source"] == r.digest(
        r.CODE / "artifacts/local-v381/pairs.json"
    )
    if op == "queue":
        P.queue(
            dict(jobs=[[k, "OSA"] for k in cfg]),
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
        assert op == "generate" and key in cfg and tag == "OSA"
        d = P.WORK / "generation" / tag / key
        d.mkdir(parents=True)
        payload = read(r.CODE / f"runs/v381/decisions/{key}.json")
        assert (
            hashlib.sha256(
                json.dumps(
                    payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
                ).encode()
            ).hexdigest()
            == cfg[key]["sha"]
        )
        model = r.Local(
            P.WORK / f"runtime-Q-{slot}/inference.sock", d, 131072, seed=cfg[key]["seed"]
        )
        ans = model("OSA", payload)
        r.write(
            d / "summary.json",
            dict(request=ans["id"], usage=ans["usage"], projection=cfg[key]["sha"]),
        )


if __name__ == "__main__":
    main(*sys.argv[1:])
