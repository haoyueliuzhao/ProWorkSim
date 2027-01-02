"""Matched historical next-action probe. Never execute historical actions or infer a repair."""

import os, sys, json, time, re, subprocess
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from native_v385 import r, P, admit, read, fixed

BASE = r.CODE / "artifacts/local-v387"

W = r.DATA / "runs/local-v387x"
A = r.DATA / "runs/local-v387a1"
IPC = r.DATA / "runs/q87x"
from replay_v387 import source, wire as previous

DESC = "Start summary with exactly one evidence decision ADOPT, REJECT, DEFER or ALREADY_KNOWN. Briefly state basis, version, action and possible verification. This is a note about the evidence card, not a command or permission."


def wire(orig, state, arm):
    assert arm == "H11"
    w = previous(orig, state, "H1")
    for t in w["tools"]:
        field = t["function"]["parameters"]["properties"].get("summary")
        if field:
            field["description"] = DESC
    return w


def prepare():
    orig = read(BASE / "probe.json")
    assert orig["file"] == r.digest(HERE.with_name("replay_v387.py"))
    for k, v in orig["cases"].items():
        path, req, state, info = source(k)
        w = wire(req, state, "H11")
        assert info == v and previous(req, state, "H1")["messages"] == w["messages"]
    fixed(
        BASE / "alignment.json",
        dict(
            jobs=[[k, "H11"] for k in orig["cases"]],
            cases=orig["cases"],
            description=DESC,
            file=r.digest(HERE),
            parent=orig["file"],
            scope="Post-hoc format check, no action execution; only summary field description changed.",
        ),
    )


def wait():
    last = r.DATA / "runs/local-v387w"
    for _ in range(360):
        if any((d / "PAUSE").exists() for d in [A, last]) or (A / "released").exists():
            return
        if (last / "released").exists():
            return subprocess.run(["/usr/bin/python3", str(HERE), "launch"], check=True)
        time.sleep(15)
    raise TimeoutError("No writer release")


def analyze(cfg):
    rows = []
    for k, arm in cfg["jobs"]:
        root = W / "generation" / k / arm
        files = list(root.glob("calls/A/*/response.json"))
        if not files:
            rows.append(dict(case=k, condition=arm, status="missing"))
            continue
        (f,) = files
        res = read(f)
        action = res["choices"][0]["message"].get("tool_calls") or []
        fn = action[0]["function"] if len(action) == 1 else {}
        try:
            summary = json.loads(fn.get("arguments", "{}")).get("summary", "") or ""
        except (ValueError, AttributeError):
            summary = ""
        verdict = re.search(r"\b(ADOPT|REJECT|DEFER|ALREADY_KNOWN)\b", str(summary))
        rows.append(
            dict(
                case=k,
                condition=arm,
                tool=fn.get("name"),
                disposition=verdict[1] if verdict else None,
                tokens=res["usage"]["total_tokens"],
                response=r.digest(f),
            )
        )
    fixed(BASE / "alignment-results.json", rows)


def main(op, *args):
    os.umask(0o077)
    assert os.getuid()
    if op == "freeze":
        return prepare()
    cfg = read(BASE / "alignment.json")
    assert r.digest(HERE) == cfg["file"]
    assert cfg["parent"] == r.digest(HERE.with_name("replay_v387.py"))
    if op == "wait":
        return wait()
    if op == "analyze":
        return analyze(cfg)
    P.ROOT = P.host.ROOT = r.DATA
    P.RUN = r.base.RUN
    r.configure("v387x", HERE)
    P.entry = lambda: [str(HERE)]
    if op == "launch":
        assert (r.DATA / "runs/local-v387w/released").exists()
        assert not W.exists() and not (A / "released").exists()
        IPC.mkdir()
        (IPC / "local-v353").symlink_to(P.WORK, target_is_directory=True)
        return P.launch(lifetime=2500)
    if op == "serve":
        P.resources.WORK = IPC / "local-v326r1"
        return r.serve("v353", *args, probe_timeout=60)
    if op in ("queue", "generate") and Path(sys.executable) != r.PY:
        os.execv(str(r.PY), [str(r.PY), str(HERE), op, *args])
    if op == "queue":

        def available(units):
            if (A / "released").exists():
                raise RuntimeError("pilot window closed")
            avoid = {
                row["card"]
                for line in (A / "progress.jsonl").read_text().splitlines()
                if (row := json.loads(line))["event"] == "loading"
            }
            return [i for i in admit(units) if i not in avoid]

        P.queue(
            cfg,
            decision_summary=lambda p: None,
            admission=available,
            capacity_check=r.capacity,
            lifetime=2220,
            max_cards=1,
        )
        (W / "released").touch()
        return analyze(cfg)
    k, arm, slot = args
    assert op == "generate" and [k, arm] in cfg["jobs"]
    root = W / "generation" / k / arm
    root.mkdir(parents=True)
    path, orig, state, info = source(k)
    assert info == cfg["cases"][k]
    w = wire(orig, state, arm)
    m = r.Local(
        W / f"runtime-Q-{slot}/inference.sock", root, info["remaining"], orig["model"], orig["seed"]
    )
    m("A", w)
    (p,) = root.glob("calls/A/*/request.json")
    assert read(p) == w


if __name__ == "__main__":
    main(*sys.argv[1:])
