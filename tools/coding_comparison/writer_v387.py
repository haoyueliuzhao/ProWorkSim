"""Paired writer development on unseen decision windows, separate from online retrieval."""

import sys, os, json, random
from pathlib import Path
from collections import Counter

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from native_v385 import ART, RUN, PLAN, P, r, read, fixed, admit

OUT = ART.parent / "local-v387"
CACHE = r.CODE / "runs/v387"

W = r.DATA / "runs/local-v387w"
A = r.DATA / "runs/local-v387a1"
IPC = r.DATA / "runs/q87w"
CHANGE = """
Reason privately in time order. Cover two links: why an independent investigation would change a decision, and how its recipient could use or decline it. Apply these constraints WITHIN the same eight keys.
1. Derive trigger, unmet question, target actor and version strictly from BEFORE. Nobody could see AFTER or Follow_through yet. A worker version is not an owner version.
2. Use AFTER only to anchor the observation to its actual actor and revision. A sent claim does not prove receipt, action, agreement or outcome. Counts never establish novelty.
3. In gap identify an uncovered decision and why a different evidence path would add value. In expected give a concrete discriminating observation and how A would act on or reject it, including a matching-version recheck if feasible. In unless give a stop condition such as an existing equivalent result. In risk name the danger of a mistaken transfer. One legal operation only. Do not prescribe an implementation, invent a case or force another member. Abstain with null when unsupported. No prose outside the JSON."""


def prepare():
    from feedback_v385 import candidates, STRATA
    from proworksim_coding.decision_contract import digest
    from observe_v385 import trace

    CACHE.mkdir(parents=True, exist_ok=True)
    pool = []
    panel = read(ART.parent / "local-v386/protocol.json")
    for stage, jobs0 in panel["blocks"].items():
        for i, a in jobs0:
            if not a.startswith("D0-"):
                continue
            source = r.DATA / f"runs/local-v386{stage}1/generation" / a / i
            if not (source / "terminal.json").exists():
                continue
            code = panel["pro"][i]["code"]
            ev = trace(source, "D0")
            for row in candidates(source, ev, code, "D0"):
                if not row["displayed"]:
                    pool.append(dict(row, seed=a.split("-")[1]))
    chosen = {}
    used = set()
    counts = Counter()
    for turn in range(4):
        for stratum, signals in STRATA.items():
            can = [
                v
                for v in pool
                if (v["case"], v["seed"], v["window"]) not in used
                and set(v["data"]["BEFORE"]["triggers"]) & signals
                and counts[v["case"]] < 4
            ]
            if not can:
                continue
            x = min(
                can,
                key=lambda v: (counts[v["case"]], digest([387, v["case"], v["seed"], v["window"]])),
            )
            used.add((x["case"], x["seed"], x["window"]))
            counts[x["case"]] += 1
            chosen[f"W{len(chosen) + 1:02d}"] = dict(x, stratum=stratum)
    assert len(chosen) >= 18
    fixed(CACHE / "windows.json", chosen)
    cfg = read(ART / "reflection.json")
    calls = {}
    jobs = []
    rng = random.Random(38703)
    for n, x in chosen.items():

        def msg(role, value):
            return dict(
                role=role,
                content=json.dumps(
                    value, sort_keys=True, ensure_ascii=False, separators=(",", ":")
                ),
            )

        for arm in rng.sample(["original", "bridge"], 2):
            jobs.append([n, arm])
            messages = [
                dict(role="system", content=cfg["prompt"] + (CHANGE if arm == "bridge" else ""))
            ]
            for i, o in cfg["examples"]:
                messages.extend([msg("user", i), msg("assistant", o)])
            messages.append(msg("user", x["data"]))
            calls[n + "-" + arm] = dict(messages=messages, max_tokens=cfg["total_output"])
    fixed(CACHE / "calls.json", calls)
    fixed(
        OUT / "writer.json",
        dict(
            jobs=jobs,
            seed=38703,
            thinking=cfg["thinking_budget"],
            model=cfg["model"],
            delta=CHANGE,
            baseline=r.digest(ART / "reflection.json"),
            files={
                p.name: r.digest(p)
                for p in [
                    HERE,
                    CACHE / "calls.json",
                    CACHE / "windows.json",
                    HERE.with_name("writer_v382.py"),
                    r.CODE / "src/proworksim_coding/lesson_contract.py",
                ]
            },
            windows=[
                dict(
                    key=n,
                    task=z["case"],
                    source_seed=z["seed"],
                    stratum=z["stratum"],
                    event=z["window"],
                )
                for n, z in chosen.items()
            ],
        ),
    )
    print(len(chosen), Counter(v["stratum"] for v in chosen.values()), counts)


def blind(cfg):
    from writer_v382 import contract
    from proworksim_coding.decision_contract import digest

    packets = {}
    keymap = {}
    w = read(CACHE / "windows.json")
    for n, arm in cfg["jobs"]:
        files = list((W / "generation" / n / arm).glob("calls/*/*/response.json"))
        if not files:
            continue
        (f,) = files
        res = read(f)
        status, card = contract(res, w[n]["data"], w[n]["refs"])
        key = digest([387, res["id"]])[:12]
        if card:
            packets[key] = dict(packet=w[n]["data"], card=card)
        keymap[key] = dict(key=n, arm=arm, status=status, tokens=res["usage"]["total_tokens"])
    fixed(CACHE / "blind-writer.json", dict(sorted(packets.items())))
    fixed(CACHE / "writer-map.json", keymap)
    print(len(keymap), len(packets))


def main(op, *args):
    os.umask(0o077)
    assert os.getuid()
    if op == "freeze":
        return prepare()
    cfg = read(OUT / "writer.json")
    if op == "blind":
        return blind(cfg)
    assert r.digest(HERE) == cfg["files"][HERE.name]
    P.ROOT = P.host.ROOT = r.DATA
    P.RUN = r.base.RUN
    r.configure("v387w", HERE)
    P.entry = lambda: [str(HERE)]
    if op == "launch":
        assert (r.DATA / "runs/local-v387h/released").exists()

        assert not W.exists() and not (A / "released").exists()
        IPC.mkdir()
        (IPC / "local-v353").symlink_to(P.WORK, target_is_directory=True)
        return P.launch(lifetime=5400)
    if op == "serve":
        P.resources.WORK = IPC / "local-v326r1"
        return r.serve("v353", *args, probe_timeout=60)
    if op in ("queue", "generate") and Path(sys.executable) != r.PY:
        os.execv(str(r.PY), [str(r.PY), str(HERE), op, *args])
    assert all(r.digest(CACHE / f) == cfg["files"][f] for f in ("calls.json", "windows.json"))
    if op == "queue":

        def available(units):
            if (A / "released").exists():
                raise RuntimeError("window closed")
            avoid = {
                json.loads(l)["card"]
                for l in (A / "progress.jsonl").read_text().splitlines()
                if json.loads(l)["event"] == "loading"
            }
            return [i for i in admit(units) if i not in avoid]

        P.queue(
            cfg,
            decision_summary=lambda p: None,
            admission=available,
            capacity_check=r.capacity,
            lifetime=5100,
            max_cards=1,
        )
        (W / "released").touch()
        return blind(cfg)
    n, arm, slot = args
    assert op == "generate" and [n, arm] in cfg["jobs"]
    root = W / "generation" / n / arm
    root.mkdir(parents=True)

    class Client(r.Local):
        def post(self, path, body):
            if path == "/v1/chat/completions":
                body = dict(body, thinking_token_budget=cfg["thinking"])
                r.write(root / "sent.json", body)
            return super().post(path, body)

    m = Client(W / f"runtime-Q-{slot}/inference.sock", root, 131072, cfg["model"], cfg["seed"])
    m("M9", read(CACHE / "calls.json")[n + "-" + arm])


if __name__ == "__main__":
    main(*sys.argv[1:])
