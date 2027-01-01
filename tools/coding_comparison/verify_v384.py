"""Separate one-slot end-to-end request check with real schemas and isolated OSA decoding."""

from pathlib import Path
import sys, os, json

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from stability_v384 import P, r, DATA, ART, devices, reserved, read, sha

REQUESTS = r.CODE / "runs/v384/requests"

PLAN = ART / "verification.json"
CASES = ["Z21", "Z22", "Z23", "Z24", "Z28", "Z29"]


def build(q):
    from scopes_v384 import CACHE, menu, clean, pool, fixed

    prior = read(CACHE / f"requests/{q}1Q.json")
    state = json.loads(prior["messages"][1]["content"])
    assert not state["active_assignments"] or set(state["members"]) == {"A"}
    assert not any("R2" in str(v) for k, v in state.items() if k != "requirements")
    state["requirements"] = clean(state["requirements"])
    t, _ = menu(state["requirements"])
    payload = pool.wire(pool.registry(t, state["team_budget_left"]), state)
    assert "R2" not in json.dumps(payload)
    fixed(REQUESTS / (q + ".json"), payload)
    return payload


def admit(units):
    if units:
        return []
    prior = DATA / "local-v384m"
    blocked = reserved() | {
        e["card"]
        for e in map(json.loads, (prior / "progress.jsonl").read_text().splitlines())
        if e["event"] == "loading"
    }
    mem = devices(timeout=45)
    return sorted(
        [i for i in mem if i not in blocked and mem[i][0] >= 43213], key=lambda i: -mem[i][0]
    )[:1]


def run(op, *args):
    assert os.getuid()
    os.umask(0o077)
    r.configure("v384v", HERE)
    P.ROOT = P.host.ROOT = r.DATA
    P.RUN = r.base.RUN
    P.entry = lambda: [str(HERE)]
    ipc = DATA / "q84v"
    if op == "freeze":
        from scopes_v384 import fixed

        REQUESTS.mkdir(parents=True, exist_ok=True)
        return fixed(
            PLAN,
            dict(
                cases={q: sha(build(q)) for q in CASES},
                seed=38301,
                repeats=3,
                temperature=0,
                cache="fresh salt",
                mix="single flight",
            ),
        )
    cfg = read(PLAN)
    binding = dict(
        script=r.digest(HERE),
        plan=r.digest(PLAN),
        client=r.digest(r.CODE / "src/proworksim_coding/model.py"),
    )
    if op == "launch":
        assert not P.WORK.exists() and admit({})
        ipc.mkdir()
        (ipc / "local-v353").symlink_to(P.WORK, target_is_directory=True)
        P.WORK.mkdir(mode=0o700)
        (DATA / P.LABEL).symlink_to(P.WORK, target_is_directory=True)
        r.write(P.WORK / "binding.json", binding)
        return print(
            P.host.unit_start(
                P.UNIT + ".service", ["/usr/bin/python3", str(HERE), "queue"], 120, 8, 5400
            )
        )
    assert binding == read(P.WORK / "binding.json")
    if op == "serve":
        P.resources.WORK = ipc / "local-v326r1"
        return r.serve("v353", *args, probe_timeout=60)
    if op == "queue":
        P.JOBS_PER_CARD = 1
        P.queue(
            dict(jobs=[(q + str(i), "probe") for i in range(cfg["repeats"]) for q in CASES]),
            decision_summary=lambda p: None,
            admission=admit,
            capacity_check=r.capacity,
            lifetime=5000,
            max_cards=1,
        )
        (P.WORK / "released").touch()
        return
    key, kind, slot = args
    assert op == "generate" and kind == "probe"
    folder = P.WORK / key
    folder.mkdir()
    payload = read(REQUESTS / (key[:3] + ".json"))
    assert sha(payload) == cfg["cases"][key[:3]]
    client = r.Local(
        P.WORK / f"runtime-Q-{slot}/inference.sock",
        folder,
        131072,
        seed=cfg["seed"],
        isolated_osa=True,
    )
    res = client("OSA", payload)
    r.write(folder / "done.json", dict(request=res["id"], usage=res["usage"]))


if __name__ == "__main__":
    run(*sys.argv[1:])
