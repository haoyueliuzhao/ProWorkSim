"""Scripted SDK and real local model controls, separate from scored tasks."""

import sys, json, os
from pathlib import Path
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from tempfile import TemporaryDirectory
from native_v385 import r, P, ART, read, pro, fixed, SEED
from proworksim_coding import pool
from proworksim_coding.temporal import Timeline
from check_v376 import Script, answer


class Control(Script):
    seed = SEED

    def __call__(self, m, wire):
        x = super().__call__(m, wire)
        if m == "OSA":
            first = x["choices"][0]["message"]["tool_calls"][0]["function"]
            args = json.loads(first["arguments"])
            if first["name"] == "ADD_MEMBER":
                args["assignments"][0]["question"] = (
                    "Which boundary behavior lacks a current observation?"
                )
            elif first["name"] == "REVISE_ASSIGNMENT":
                args["question"] = "Which transition explains the difference at the public entry?"
            first["arguments"] = json.dumps(args)
        return x


def sdk():
    iid, row = next(iter(read(ART / "panel.json")["pro"].items()))
    task = dict(pro.public(iid, row), restart=True, evidence_contract=True)
    with TemporaryDirectory(dir=r.DATA / "runs") as tmp:
        d = Path(tmp) / "control"
        m = Control("D")
        m.lessons = read(ART / "astra.json")
        term = pool.run(task, "D0", m, d)
        ev = read(d / "timeline.json")
        decisions = [x for x in ev if x["event_type"] == "partner_decision"]
        report = dict(
            actors=dict(m.calls),
            finished=term["finished"],
            actions=[(x["operation"], x["status"], x.get("error")) for x in decisions],
            bound=[x["gap_id"] for x in ev if x["event_type"] == "pool_work"],
        )
        print(report)
        assert (
            report["finished"]
            and m.calls["B"]
            and report["bound"]
            and all(x["menu_hash"] for x in decisions)
        )
        fixed(ART / "sdk.json", dict(report, ok=True, fixture=True))


def fixture(name):
    t = Timeline(
        dict(
            instance_id="synthetic-" + name,
            issue="Preserve old client defaults for empty queries. Reject malformed imports with a precise error. These use separate entry points.",
            base_tree="base",
            requirements={
                "R1": "The old client must preserve defaults for an empty query.",
                "R2": "The importer should identify the originating input field.",
            },
            run_id=name,
            gap_assignment=True,
            pool="D",
            four_views=True,
            flow=True,
            contract_v354=True,
            reliable=True,
            evidence_contract=True,
            restart=True,
            pool_protocol="v376",
            team_tokens=5000000,
        )
    )
    pool.opening(t)
    return t


def decide(sock, folder, name):
    d = folder / name
    m = r.Local(sock, d, seed=SEED, isolated_osa=True)
    m.audit_contract = True
    t = fixture(name)
    if name == "with":
        t.task["lessons"] = read(ART / "astra.json")
    c = pool.Pool()
    c.folder = d
    c.runtime = ({}, defaultdict(list), {}, set())
    c.assess(t, m)
    dec = [e for e in t.events if e["event_type"] == "partner_decision"]
    return dict(
        valid=bool(dec and dec[-1]["status"] == "accepted"),
        decisions=[
            dict(id=e["request"], op=e["operation"], status=e["status"], error=e.get("error"))
            for e in dec
        ],
        bound=[e["gap_id"] for e in t.events if e["event_type"] == "pool_work"],
        advice=[e["experience_ids"] for e in t.events if e["event_type"] == "decision_window"],
        tokens=m.used,
    )


def live(sock, folder):
    folder.mkdir()

    def distinct(tag):
        prompt = dict(
            messages=[dict(role="user", content=f"Return just the single word {tag}.")],
            max_tokens=512,
        )
        worker = r.Local(sock, folder / tag, seed=SEED, isolated_osa=True)
        response = worker("A", prompt)
        result = response["choices"][0]["message"]["content"] or ""
        return dict(
            own=tag in result,
            other=any(x in result for x in ("AmberOak", "BlueMaple") if x != tag),
            tokens=worker.used,
        )

    with ThreadPoolExecutor(4) as p:
        tests = [p.submit(distinct, tag) for tag in ("AmberOak", "BlueMaple")]
        osa = [p.submit(decide, sock, folder, tag) for tag in ("without", "with")]
        outcomes = [f.result() for f in osa]
        workers = [f.result() for f in tests]
    data = dict(osa=outcomes, workers=workers)
    r.write(folder / "checks.json", data)
    assert all(x["own"] and not x["other"] for x in workers) and all(x["valid"] for x in outcomes)
    assert not any(outcomes[0]["advice"]) and any(outcomes[1]["advice"])
    fixed(ART / "live.json", dict(data, ok=True))


if __name__ == "__main__":
    sdk()
