"""Paired writer development on unseen decision windows, separate from online retrieval."""

import sys, os, json, random
from pathlib import Path
from collections import Counter

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from native_v385 import ART, RUN, PLAN, P, r, read, fixed, admit

OUT = ART.parent / "local-v386"
CACHE = r.CODE / "runs/v386"
OLD = r.CODE / "runs/v385"
W = r.DATA / "runs/local-v386w"
A = r.DATA / "runs/local-v386a1"
IPC = r.DATA / "runs/q86w"
CHANGE = """\nUse a receipt as an audit of a decision, never as a fact known before that decision. Identify one unresolved question already visible BEFORE. Check the actor, recipient, assignment and revision against the chosen AFTER observation. Unreturned work does not prove a missed check. An exit code or a priority change is not evidence that a behavior was tested. If recommending owner focus, identify the specific unresolved decision and a distinct source of evidence that could change it. Otherwise abstain. Specify a concrete exception that cancels the need. Return exactly one JSON object or null, with no explanation or markdown."""


def prepare():
    from feedback_v385 import candidates, STRATA
    from proworksim_coding.decision_contract import digest

    prev = read(OLD / "windows.json")
    prior = {(x["case"], x["arm"], x["window"]) for x in prev.values()}
    panel = read(PLAN)
    pool = []
    for i, arm in panel["jobs"]:
        if not arm.startswith("D0-"):
            continue
        code = panel["pro"][i]["code"]
        pool.extend(
            x
            for x in candidates(
                RUN / "generation" / arm / i, read(OLD / f"{code}-D0.json"), code, "D0"
            )
            if (code, "D0", x["window"]) not in prior and not x["displayed"]
        )
    chosen = {}
    used = set()
    counts = Counter()
    for turn in range(4):
        for stratum, signals in STRATA.items():
            can = [
                v
                for v in pool
                if (v["case"], v["window"]) not in used
                and set(v["data"]["BEFORE"]["triggers"]) & signals
                and counts[v["case"]] < 4
            ]
            if not can:
                continue
            x = min(can, key=lambda v: (counts[v["case"]], digest([386, v["case"], v["window"]])))
            used.add((x["case"], x["window"]))
            counts[x["case"]] += 1
            chosen[f"W{len(chosen) + 1:02d}"] = dict(x, stratum=stratum)
    assert len(chosen) >= 18
    fixed(CACHE / "windows.json", chosen)
    cfg = read(ART / "reflection.json")
    calls = {}
    jobs = []
    rng = random.Random(38603)
    for n, x in chosen.items():

        def msg(role, value):
            return dict(
                role=role,
                content=json.dumps(
                    value, sort_keys=True, ensure_ascii=False, separators=(",", ":")
                ),
            )

        for arm in rng.sample(["original", "feedback"], 2):
            jobs.append([n, arm])
            messages = [
                dict(role="system", content=cfg["prompt"] + (CHANGE if arm == "feedback" else ""))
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
            seed=38603,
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
                dict(key=n, task=z["case"], stratum=z["stratum"], event=z["window"])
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
        key = digest([386, res["id"]])[:12]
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
    assert r.digest(HERE) == cfg["files"][HERE.name]
    P.ROOT = P.host.ROOT = r.DATA
    P.RUN = r.base.RUN
    r.configure("v386w", HERE)
    P.entry = lambda: [str(HERE)]
    if op == "launch":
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
