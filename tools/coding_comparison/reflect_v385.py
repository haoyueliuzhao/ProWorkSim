"""Run the second-stage writer only on completed, verified-in-the-log pilot trajectories."""

from pathlib import Path
import json, sys, os, time

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from native_v385 import P, r, RUN, ART, PLAN, read, fixed, admit

CACHE = r.CODE / "runs/v385"
CONF = ART / "reflection.json"
WRITER = r.DATA / "runs/local-v385w"


def settings():
    from feedback_v385 import STRATA, PROMPT

    return dict(
        prompt=PROMPT,
        examples=read(ART.parent / "local-v382/plan.json")["demos"],
        model=read(PLAN)["model"],
        total_output=8192,
        thinking_budget=4096,
        seed=38502,
        max_per_task=6,
        max_per_group=8,
        strata={k: sorted(v) for k, v in STRATA.items()},
        files={
            f.name: r.digest(f)
            for f in (
                HERE,
                HERE.with_name("feedback_v385.py"),
                HERE.with_name("observe_v385.py"),
                HERE.with_name("evidence_v376.py"),
                HERE.with_name("inputs_v381.py"),
            )
        },
        stages="After main queue release only. At most 48 calls, one attempt each. Quarantine pending two blind reviews, no G2-R.",
    )


def prepare():
    import feedback_v385 as fb
    from observe_v385 import collect

    assert read(CONF) == settings()
    rows = collect()
    if len(rows) != 30:
        raise RuntimeError("Missing trial record; keep this stage pending for audit")
    fb.main()
    windows = read(CACHE / "windows.json")
    assert 0 < len(windows) <= 48
    cfg = read(CONF)
    examples = []

    def message(role, item):
        return dict(
            role=role,
            content=json.dumps(item, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
        )

    for user, example in cfg["examples"]:
        examples.extend((message("user", user), message("assistant", example)))
    tasks = {}
    for key, item in windows.items():
        data = item["data"]
        payload = dict(
            messages=[dict(role="system", content=cfg["prompt"]), *examples, message("user", data)],
            max_tokens=cfg["total_output"],
        )
        tasks[key] = payload
    fixed(CACHE / "calls.json", tasks)
    return tasks


def packet():
    from writer_v382 import contract
    from proworksim_coding.decision_contract import digest

    packets = {}
    links = {}
    for k, x in read(CACHE / "windows.json").items():
        directory = WRITER / "generation" / k
        files = list(directory.glob("calls/M9/*/response.json"))
        if not files:
            links[k] = dict(key=k, status="unresolved")
            continue
        (path,) = files
        res = read(path)
        tag = digest([385, k, res["id"]])[:12]
        gate, card = contract(res, x["data"], x["refs"])
        links[tag] = dict(key=k, status=gate, tokens=res["usage"]["total_tokens"])
        if card:
            packets[tag] = dict(packet=x["data"], card=card)
    fixed(CACHE / "blind-writer.json", dict(sorted(packets.items())))
    fixed(CACHE / "writer-map.json", links)
    print("pending blind review", len(packets), "of", len(links))


def main(op, *args):
    assert os.getuid()
    os.umask(0o077)
    P.ROOT = P.host.ROOT = r.DATA
    P.RUN = r.base.RUN
    r.configure("v385w", HERE)
    P.entry = lambda: [str(HERE)]
    if op in ("freeze", "arm", "wait", "queue", "review") and Path(sys.executable) != r.PY:
        os.execv(str(r.PY), [str(r.PY), str(HERE), op, *args])
    if op == "freeze":
        return fixed(CONF, settings())
    cfg = read(CONF)
    assert cfg["files"][HERE.name] == r.digest(HERE)
    if op == "arm":
        assert settings() == cfg and not WRITER.exists() and RUN.exists()
        return print(
            P.host.unit_start(
                "proworksim-v385-observe.service", [str(r.PY), str(HERE), "wait"], 200, 12, 88000
            )
        )
    ipc = r.DATA / "runs/q85w"
    if op == "wait":
        from observe_v385 import collect

        while not (RUN / "released").exists():
            if (RUN / "PAUSE").exists() or (CACHE / "PAUSE").exists():
                return
            if list((RUN / "generation").glob("*/*/arm.json")):
                try:
                    collect()
                except Exception as exc:
                    print("audit pending", repr(exc), flush=True)
            time.sleep(90)
        if (RUN / "PAUSE").exists() or (CACHE / "PAUSE").exists():
            return
        assert not P.WORK.exists() and (r.DATA / "runs/local-v385c/released").exists()
        prepare()
        ipc.mkdir()
        (ipc / "local-v353").symlink_to(P.WORK, target_is_directory=True)
        P.WORK.mkdir(mode=0o700)
        WRITER.symlink_to(P.WORK, target_is_directory=True)
        r.write(
            P.WORK / "binding.json", dict(hash=r.digest(CACHE / "calls.json"), plan=r.digest(CONF))
        )
        return print(
            P.host.unit_start(P.UNIT + ".service", [str(r.PY), str(HERE), "queue"], 600, 20, 14400)
        )
    if op == "review":
        return packet()
    if op == "serve":
        P.resources.WORK = ipc / "local-v326r1"
        return r.serve("v353", *args, probe_timeout=60)
    assert read(P.WORK / "binding.json") == dict(
        hash=r.digest(CACHE / "calls.json"), plan=r.digest(CONF)
    )
    jobs = read(CACHE / "calls.json")
    if op == "queue":
        P.queue(
            dict(jobs=[[k, "M9"] for k in jobs]),
            decision_summary=lambda p: None,
            admission=admit,
            capacity_check=r.capacity,
            lifetime=14000,
            max_cards=5,
        )
        (P.WORK / "released").touch()
        return packet()
    k, tag, slot = args
    assert op == "generate" and tag == "M9" and k in jobs
    root = P.WORK / "generation" / k
    root.mkdir(parents=True)

    class Client(r.Local):
        def post(self, path, body):
            if path == "/v1/chat/completions":
                body = dict(body, thinking_token_budget=cfg["thinking_budget"])
                r.write(root / "sent.json", body)
            return super().post(path, body)

    m = Client(P.WORK / f"runtime-Q-{slot}/inference.sock", root, 131072, cfg["model"], cfg["seed"])
    m(tag, jobs[k])


if __name__ == "__main__":
    main(*sys.argv[1:])
