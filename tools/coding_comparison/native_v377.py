"""G2. Exactly one frozen pass; only the dynamic organizer receives advice."""

import sys, os, random, time
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from native_v376 import r, P, slots, read, files, pro, fixed, RAW, ART as OLD
from verifier_v376 import grade

ART = OLD.parent / "local-v377"
ARMS = ["S", "D0", "D+A"]
SOURCES = {"D+A": "MA"}
SEEDS = [37701, 37702]


def panel(changes):
    from freeze_v376 import control
    import clusters_v376 as cm

    table = read(OLD / "cohorts.json")
    cat = read(OLD / "catalog.json")["rows"]
    initial = {c["stages"]["G2"] for c in table["clusters"]}
    assert changes.keys() <= initial
    previous = {c["stages"][g] for c in table["clusters"] for g in c["stages"]}
    assert previous.isdisjoint(changes.values())
    m = {}
    log = []
    orig = cm.MATCH
    revised = []
    for c in table["clusters"]:
        i = c["stages"]["G2"]
        j = changes.get(i, i)
        assert cat[i]["lang"] == cat[j]["lang"]
        if j != i:
            assert not control(i)["ok"]
            log.append(
                dict(
                    cluster=c["cluster"],
                    old=i,
                    new=j,
                    before=cat[i]["title"],
                    after=cat[j]["title"],
                )
            )
        c["stages"]["G2"] = j
        revised.append((c["mechanism"], c["contract"], *c["stages"].values()))
        iid = cat[j]["iid"]
        row = control(j)
        assert (
            row["ok"]
            and row["gold"]
            and not row["empty"]
            and row["target"]
            and row["instance_id"] == iid
        ), j
        assert pro.public(iid, row)["requirements"]
        m[iid] = row
    try:
        cm.MATCH = revised
        cm.audit()
    finally:
        cm.MATCH = orig
    assert len(m) == 30 and not set(m) & read(OLD / "G1.json")["pro"].keys()
    return dict(
        pro=m, amendments=log, rows={c["cluster"]: c["stages"]["G2"] for c in table["clusters"]}
    )


def jobs(ids):
    out = []
    for seed in SEEDS:
        rng = random.Random(seed)
        for iid in rng.sample(list(ids), len(ids)):
            out.extend([[iid, f"{arm}-{seed}"] for arm in rng.sample(ARMS, len(ARMS))])
    return out


def freeze():
    design = read(ART / "panel.json")
    libs = read(ART / "libraries.json")
    assert not libs["M9"] and all(libs[k] for k in SOURCES.values())
    assert read(ART / "sdk.json")["ok"]
    assert (r.DATA / "runs/local-v377m/released").exists()
    seal = files()
    for path in [
        *sorted(HERE.parent.glob("*_v377.py")),
        HERE.with_name("native_v376.py"),
        HERE.with_name("verifier_v376.py"),
        OLD / "cohorts.json",
        OLD / "G1.json",
        *(
            ART / k
            for k in [
                "source.json",
                "G1-audit.json",
                "information.json",
                "panel.json",
                "quality.json",
                "libraries.json",
                "sdk.json",
            ]
        ),
    ]:
        seal["files"][str(path.relative_to(r.CODE))] = r.digest(path)
    fixed(
        ART / "G2.json",
        dict(
            **design,
            **seal,
            jobs=jobs(design["pro"]),
            seeds=SEEDS,
            arms=ARMS,
            libraries=SOURCES,
            cap=5000000,
            max_cards=5,
            model="Qwen/Qwen3.5-9B",
            thinking=True,
            api=False,
            cn=False,
            primary="D+A vs D0. Average both seeds within task, also compare D0 and D+A to S.",
            omitted={"D+9": "No qualified M9 cards; no intervention and no outcome estimated."},
        ),
    )


def main(op, *args):
    assert os.getuid()
    os.umask(0o077)
    if op == "panel":
        return fixed(ART / "panel.json", panel(dict(tuple(map(int, x.split("="))) for x in args)))
    if op == "freeze":
        return freeze()
    r.configure("v377g2", HERE)
    P.ROOT = P.host.ROOT = r.DATA
    P.RUN = r.base.RUN
    P.entry = lambda: [str(HERE)]
    ipc = r.DATA / "runs/q77g"
    life = 72 * 3600
    p = read(ART / "G2.json")
    if op in ("launch", "generate", "score"):
        for root, key in [(r.CODE, "files"), (r.CACHE / "src/asyncode-sdk", "sdk_files")]:
            for k, v in p[key].items():
                if r.digest(root / k) != v:
                    raise ValueError(k)
    if op == "launch":
        assert not P.WORK.exists() and (r.DATA / "runs/local-v377m/released").exists()
        assert p["jobs"] == jobs(p["pro"]) and len(p["jobs"]) == 180
        ipc.mkdir()
        (ipc / "local-v353").symlink_to(P.WORK, target_is_directory=True)
        return P.launch(lifetime=life)
    if op == "serve":
        P.resources.WORK = ipc / "local-v326r1"
        return r.serve("v353", *args, probe_timeout=60)
    if op in ("queue", "generate") and Path(sys.executable) != r.PY:
        os.execv(str(r.PY), [str(r.PY), str(HERE), op, *args])
    if op == "queue":
        (P.WORK / "started").touch(exist_ok=False)
        return P.queue(
            p, admission=slots, capacity_check=r.capacity, lifetime=life - 300, max_cards=5
        )
    iid, arm, slot = args
    assert [iid, arm] in p["jobs"]
    row = p["pro"][iid]
    assert all(r.digest(pro.TASKS / iid / k) == v for k, v in row["hashes"].items())
    root = P.WORK / "generation" / arm / iid
    if op == "score":
        out = P.WORK / "scores" / arm / iid
        raw = read(root / "prediction.json")["model_patch"].encode()
        return r.write(out / "score.json", grade(iid, row, raw, out))
    assert op == "generate" and not root.exists()
    from proworksim_coding.pool import run

    group, seed = arm.split("-")
    model = r.Local(
        P.WORK / f"runtime-Q-{slot}/inference.sock", root, p["cap"], p["model"], int(seed)
    )
    model.delivery_guard = True
    if group in SOURCES:
        model.lessons = read(ART / "libraries.json")[SOURCES[group]]
        model.transfer_v377 = True
    task = dict(pro.public(iid, row), restart=True, bounded_go=row.get("bounded_go", False))
    start = time.monotonic()
    term = run(task, "S" if group == "S" else "D0", model, root)
    assert term["tokens"] == model.used <= model.budget
    r.write(
        root / "arm.json",
        dict(group=group, seed=int(seed), seconds=time.monotonic() - start, logical=model.used),
    )


if __name__ == "__main__":
    main(*sys.argv[1:])
