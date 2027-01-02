"""Single-pass S/D0/D+A pilot. One model per socket, no online learning."""

import sys, os, time, json, random, subprocess, hashlib
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from native_v376 import r, P, pro, files, read, fixed
from native_v347 import devices, reserved
from verifier_v376 import grade

ART = r.CODE / "artifacts/local-v385"
PLAN = ART / "pilot.json"
PRIOR = ART.parent / "local-v381"
RUN = r.DATA / "runs/local-v385p"
ARMS = ("S", "D0", "D+A")
SEED = 38501
CODES = "C01 C03 C05 C07 C08 C10 C12 C13 C14 C29".split()


def prepare():
    from retrieve_v379 import RULES, bind

    ART.mkdir(exist_ok=True)
    old = ART.parent / "local-v377"
    cards = read(old / "libraries.json")["MA"]
    assert len(cards) == 51
    from inputs_v381 import digest

    assert digest(cards) == read(ART.parent / "local-v379/library-guards.json")["library"]
    bank = bind(cards, RULES)
    scores = read(old / "quality.json")["records"]
    selected = []
    for i in [0, 1, 5, 10, 14, 19, 23, 41, 42, 44, 46, 50]:
        item = bank[i]
        record = scores[item["id"]]
        assert (
            record["status"] == "active"
            and record["review"]["safe"]
            and record["review"]["scores"][0] == 2
            and sum(record["review"]["scores"]) >= 9
        )
        selected.append(item)
    fixed(ART / "astra.json", selected)
    cases = {}
    quality = read(PRIOR / "quality.json")
    catalog = read(ART.parent / "local-v376/catalog.json")["rows"]
    assert sorted(k for k, x in quality.items() if x.get("ready_for_final_review")) == CODES
    for code in CODES:
        ref = read(PRIOR / f"control-{code}.json")
        assert ref["gate"] and ref["repeatable"]
        iid = catalog[ref["row"]]["iid"]
        info = json.loads(pro.docker("image", "inspect", ref["image"]))[0]
        assert info["Id"] == ref["image"] and not info["Config"].get("Volumes")
        folder = pro.TASKS / iid
        row = dict(
            code=code,
            actor_image=ref["image"],
            actor_head=ref["gold"]["actor_head"],
            base_tree=ref["gold"]["base_tree"],
            directory=info["Config"]["WorkingDir"],
            bounded_go=True,
            hashes={
                str(f.relative_to(folder)): r.digest(f)
                for f in sorted(folder.rglob("*"))
                if f.is_file() and "solution" not in f.parts
            },
        )
        assert row["directory"] in ("/app", "/testbed")
        x = pro.public(iid, row)
        assert x["issue"] and x["requirements"], code
        cases[iid] = row
        print(code, len(x["requirements"]), row["directory"], flush=True)
    gen = random.Random(SEED)
    jobs = [
        [iid, f"{a}-{SEED}"] for iid in gen.sample(list(cases), 10) for a in gen.sample(ARMS, 3)
    ]
    fixed(
        ART / "panel.json",
        dict(
            pro=cases,
            jobs=jobs,
            arms=list(ARMS),
            seed=SEED,
            cap=5000000,
            model="Qwen/Qwen3.5-9B",
            thinking=True,
            api=False,
            cn=False,
            max_cards=5,
            primary="Correct delivery per all 10 enrolled tasks by arm. Score code separately. Paired descriptive only. No retries of submitted calls.",
            endpoints=[
                "completed investigations",
                "independent nonduplicate valid findings",
                "delivered to A",
                "explicit adoption",
                "same final revision checks",
                "correct delivery",
                "usage",
                "time",
            ],
        ),
    )


def fingerprint():
    seal = files()
    for p in [
        HERE,
        HERE.with_name("check_v385.py"),
        HERE.with_name("native_v339.py"),
        HERE.with_name("native_v376.py"),
        HERE.with_name("verifier_v376.py"),
        HERE.with_name("pro_v374.py"),
        ART / "astra.json",
        ART / "panel.json",
    ]:
        seal["files"][str(p.relative_to(r.CODE))] = r.digest(p)
    return seal


def admit(units):
    mem = devices(timeout=45)
    busy = reserved() | {u["card"] for u in units.values()}
    return sorted(
        [c for c in mem if c not in busy and mem[c][0] >= 43213], key=lambda c: -mem[c][0]
    )[: 5 - len(units)]


def execute(op, *args, recovery=False):
    assert os.getuid()
    os.umask(0o077)
    if op == "prepare":
        return prepare()
    if op == "freeze":
        assert read(ART / "sdk.json")["ok"]
        return fixed(PLAN, dict(**read(ART / "panel.json"), **fingerprint()))
    cfg = read(ART.parent / "local-v385r/pilot.json" if recovery else PLAN)
    gate = op.startswith("gate_")
    if gate:
        op = op[5:]
    mode = "385r" if recovery else "385c" if gate else "385p"
    r.configure("v" + mode, HERE)
    P.ROOT = P.host.ROOT = r.DATA
    P.RUN = r.base.RUN
    P.entry = lambda: (
        [str(HERE), "repeat"] if recovery else [str(HERE), "gate"] if gate else [str(HERE)]
    )
    ipc = r.DATA / "runs" / ("q" + mode[1:])
    if op == "serve":
        P.resources.WORK = ipc / "local-v326r1"
        return r.serve("v353", *args, probe_timeout=60)
    if op in ("launch", "generate", "score"):
        for root, k in [(r.CODE, "files"), (r.CACHE / "src/asyncode-sdk", "sdk_files")]:
            for path, checksum in cfg[k].items():
                if r.digest(root / path) != checksum:
                    raise ValueError(path)
    if op == "launch":
        assert not P.WORK.exists() and len(cfg["jobs"]) == (6 if recovery else 30)
        if recovery:
            assert (r.DATA / "runs/local-v385w/released").exists() and (RUN / "released").exists()
        if not gate:
            assert read(ART / "live.json")["ok"] and (r.DATA / "runs/local-v385c/released").exists()
        ipc.mkdir()
        (ipc / "local-v353").symlink_to(P.WORK, target_is_directory=True)
        return P.launch(lifetime=7200 if gate else 86400)
    if op in ("queue", "generate") and Path(sys.executable) != r.PY:
        os.execv(str(r.PY), [str(r.PY), *P.entry(), op, *args])
    if op == "queue":
        if gate:
            P.queue(
                dict(jobs=[["live", "demo"]]),
                decision_summary=lambda p: None,
                admission=admit,
                capacity_check=r.capacity,
                lifetime=6600,
                max_cards=1,
            )
        else:
            P.queue(
                cfg,
                admission=admit,
                capacity_check=r.capacity,
                lifetime=85800,
                max_cards=cfg["max_cards"],
                pin_tasks=True,
            )
        (P.WORK / "released").touch()
        return
    iid, arm, slot = args
    sock = P.WORK / f"runtime-Q-{slot}/inference.sock"
    if gate:
        from check_v385 import live

        return live(sock, P.WORK / "gate")
    assert [iid, arm] in cfg["jobs"]
    row = cfg["pro"][iid]
    root = P.WORK / "generation" / arm / iid
    if op == "score":
        out = P.WORK / "scores" / arm / iid
        patch = read(root / "prediction.json")["model_patch"].encode()
        return r.write(out / "score.json", grade(iid, row, patch, out))
    assert op == "generate" and not root.exists()
    from proworksim_coding.pool import run

    assert all(r.digest(pro.TASKS / iid / k) == v for k, v in row["hashes"].items())
    group, seed = arm.split("-")
    model = r.Local(sock, root, cfg["cap"], cfg["model"], int(seed), isolated_osa=True)
    model.delivery_guard = True
    if group == "D+A":
        model.lessons = read(ART / "astra.json")
    task = dict(pro.public(iid, row), restart=True, bounded_go=True, evidence_contract=True)
    if recovery:
        task["recovery_v385"] = True
    start = time.monotonic()
    term = run(task, "S" if group == "S" else "D0", model, root)
    assert term["tokens"] == model.used <= cfg["cap"]
    r.write(
        root / "arm.json",
        dict(
            group=group,
            seed=int(seed),
            seconds=time.monotonic() - start,
            logical=model.used,
            slot=slot,
        ),
    )


if __name__ == "__main__":
    if sys.argv[1] == "repeat":
        execute(*sys.argv[2:], recovery=True)
    elif sys.argv[1] == "gate":
        execute("gate_" + sys.argv[2], *sys.argv[3:])
    else:
        execute(*sys.argv[1:])
