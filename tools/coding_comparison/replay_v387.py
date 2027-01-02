"""Matched historical next-action probe. Never execute historical actions or infer a repair."""

import os, sys, json, random, re
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from native_v385 import r, P, admit, read, fixed

BASE = r.CODE / "artifacts/local-v387"
OLD = read(BASE.parent / "local-v386/protocol.json")
W = r.DATA / "runs/local-v387h"
A = r.DATA / "runs/local-v387a1"
IPC = r.DATA / "runs/q87h"
CHOICES = [
    ("C07", "D+A", 2, 458),
    ("C14", "D0", 1, 391),
    ("C14", "D+A", 2, 326),
    ("C10", "D+A", 1, 887),
    ("C10", "D+A", 2, 834),
    ("C12", "D0", 1, 768),
    ("C29", "D+A", 1, 425),
]
NOTICE = """Process the evidence card before choosing your next normal action. In the summary of that tool give ADOPT, REJECT, DEFER or ALREADY_KNOWN and a short basis. Tie the choice to the version and state what could verify it. No extra tool, mandatory approval, or obligation to agree. All card fields are existing observations. Do not infer a success from receiving a report."""


def source(case):
    code, arm, seed, n = CHOICES[int(case) - 1]
    a = f"{arm}-{38600 + seed}"
    (d,) = [
        r.DATA / f"runs/local-v386{k}1" / "generation" / group / iid
        for k, rows in OLD["blocks"].items()
        for iid, group in rows
        if group == a and OLD["pro"][iid]["code"] == code
    ]
    events = read(d / "timeline.json")
    assert events[n - 1]["event_id"] == n
    act = next(
        x
        for x in events[n:]
        if x["actor"] == "A" and x["event_type"] == "action" and x.get("requests")
    )
    paths = {read(f)["id"]: f.parent for f in (d / "calls/A").glob("*/response.json")}
    req = paths[act["requests"][-1]] / "request.json"
    orig = read(req)
    assert (
        orig["tools"]
        and orig["temperature"] == 1
        and orig["chat_template_kwargs"] == dict(enable_thinking=True)
    )
    lines = orig["messages"][-1]["content"].splitlines(keepends=True)
    state = json.loads(lines[2])
    left = state["coordination"]["remaining_team_tokens"] - sum(
        read(paths[z] / "response.json")["usage"]["total_tokens"] for z in act["requests"][:-1]
    )
    assert state["execution_evidence"]["tree"] == state["current_tree"]
    return (
        req,
        orig,
        state,
        dict(
            code=code,
            arm=a,
            event=n,
            action=act["event_id"],
            remaining=left,
            tools=[t["function"]["name"] for t in orig["tools"]],
            tree=state["current_tree"],
            request=r.digest(req),
            last_checkpoint=len(read(d / "inflight.json")["timeline"]["events"]),
        ),
    )


def card(state):
    fields = {
        "gap": ["assignment", "version_risks", "peer_tasks"],
        "observation": ["handoffs", "activity_feed"],
        "evidence": ["execution_evidence", "candidate_health", "received_sources"],
        "version": ["current_tree", "graph_revision"],
        "limitations": ["check_scope", "pending_handoffs"],
    }
    result = {k: {x: state.pop(x) for x in keys if x in state} for k, keys in fields.items()}
    return result


def wire(orig, state, arm):
    from copy import deepcopy

    w = deepcopy(orig)
    if arm == "H1":
        s = deepcopy(state)
        s["evidence_card"] = card(s)
        # Reversible regrouping: identical source contents, no information from later actions.
        restored = {k: v for k, v in s.items() if k != "evidence_card"}
        for group in s["evidence_card"].values():
            restored.update(group)
        assert restored == state
        lines = w["messages"][-1]["content"].splitlines(keepends=True)
        lines[2] = json.dumps(s) + "\n"
        w["messages"][-1]["content"] = "".join(lines) + "\n" + NOTICE
    return w


def prepare():
    cases = {}
    jobs = []
    rng = random.Random(387)
    for i in range(1, 8):
        k = str(i)
        path, orig, state, info = source(k)
        assert wire(orig, state, "H0") == orig and wire(orig, state, "H1")["tools"] == orig["tools"]
        cases[k] = info
        jobs.extend([k, arm] for arm in rng.sample(["H0", "H1"], 2))
    fixed(
        BASE / "probe.json",
        dict(
            jobs=jobs,
            cases=cases,
            notice=NOTICE,
            file=r.digest(HERE),
            scope="v386 original owner request, one new response per arm, no execution. No paired coding, OSA or score attribution.",
        ),
    )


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
    fixed(BASE / "probe-results.json", rows)


def main(op, *args):
    os.umask(0o077)
    assert os.getuid()
    if op == "freeze":
        return prepare()
    cfg = read(BASE / "probe.json")
    assert r.digest(HERE) == cfg["file"]
    if op == "analyze":
        return analyze(cfg)
    P.ROOT = P.host.ROOT = r.DATA
    P.RUN = r.base.RUN
    r.configure("v387h", HERE)
    P.entry = lambda: [str(HERE)]
    if op == "launch":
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
