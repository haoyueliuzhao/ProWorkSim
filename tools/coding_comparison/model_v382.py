"""v382 paired writer and OSA calls. No benchmark jobs."""

from pathlib import Path
import sys, os, json, hashlib

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from native_v376 import P, r, slots, read


def main(op, *args, entry=HERE):
    version = {HERE: 382, HERE.with_name("model_v383.py"): 383}[entry]
    assert os.getuid()
    os.umask(0o077)
    suffix = "r" if version == 383 else "m"
    r.configure(f"v{version}{suffix}", entry)
    P.ROOT = P.host.ROOT = r.DATA
    P.RUN = r.base.RUN
    ipc = r.DATA / f"runs/q{version % 100}{suffix}"
    P.entry = lambda: [str(entry)]
    cfg = read(r.CODE / f"artifacts/local-v{version}/plan.json")["calls"]
    if op == "launch":
        assert (
            r.DATA
            / ("runs/local-v381t/released" if version == 382 else "runs/local-v383m/released")
        ).is_file() and not P.WORK.exists()
        ipc.mkdir()
        (ipc / "local-v353").symlink_to(P.WORK, target_is_directory=True)
        P.WORK.mkdir(mode=0o700)
        (r.DATA / "runs" / P.LABEL).symlink_to(P.WORK, target_is_directory=True)
        r.write(
            P.WORK / "binding.json",
            dict(
                script=r.digest(HERE),
                entry=r.digest(entry),
                source=r.digest(r.CODE / f"artifacts/local-v{version}/plan.json"),
            ),
        )
        return print(
            P.host.unit_start(
                P.UNIT + ".service", ["/usr/bin/python3", str(entry), "queue"], 650, 24, 17000
            )
        )
    seal = read(P.WORK / "binding.json")
    assert (
        seal["entry"] == r.digest(entry)
        and seal["script"] == r.digest(HERE)
        and seal["source"] == r.digest(r.CODE / f"artifacts/local-v{version}/plan.json")
    )
    if op == "queue":
        P.queue(
            dict(jobs=[[k, v["kind"]] for k, v in cfg.items()]),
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
        assert op == "generate" and key in cfg and tag == cfg[key]["kind"]
        d = P.WORK / "generation" / tag / key
        d.mkdir(parents=True)
        payload = read(r.CODE / f"runs/v{version}/requests/{key}.json")
        assert (
            hashlib.sha256(
                json.dumps(
                    payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
                ).encode()
            ).hexdigest()
            == cfg[key]["sha"]
        )

        class Client(r.Local):
            def post(self, path, body):
                if path == "/v1/chat/completions":
                    if tag == "writer":
                        body = dict(body, thinking_token_budget=cfg[key]["thinking"])
                    r.write(d / "sent.json", body)
                return super().post(path, body)

        model = Client(
            P.WORK / f"runtime-Q-{slot}/inference.sock", d, 131072, seed=cfg[key]["seed"]
        )
        ans = model(tag, payload)
        r.write(
            d / "summary.json",
            dict(request=ans["id"], usage=ans["usage"], projection=cfg[key]["sha"]),
        )


if __name__ == "__main__":
    main(*sys.argv[1:])
