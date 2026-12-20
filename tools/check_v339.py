"""v338.1. Replay failed addresses, then exercise live OpenHands without inference."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
from check_native_team import public_task, DEFAULT_MODEL
from proworksim_coding.actor import Actor
from proworksim_coding.independent import FIELDS
from proworksim_coding.managed import run
from proworksim_coding.coordination import fixed, view

PANEL = "artifacts/local-v339/panel.json"


def answer(op, args):
    fn = dict(name=op, arguments=json.dumps(args))
    msg = dict(
        role="assistant",
        content=None,
        tool_calls=[dict(type="function", id=uuid4().hex, function=fn)],
    )
    return dict(
        id=uuid4().hex,
        model=DEFAULT_MODEL,
        object="chat.completion",
        created=1,
        choices=[dict(index=0, finish_reason="tool_calls", message=msg)],
        usage=dict(prompt_tokens=70, completion_tokens=30, total_tokens=100),
    )


def schema(wire):
    return {t["function"]["name"]: t["function"]["parameters"] for t in wire["tools"]}


def replay(task, folder):
    cases = json.loads(Path("artifacts/local-v338/closed-audit.json").read_bytes())["branches"]
    tests = []
    for r in cases:
        attempts = [a for a in r["attempts"] if a["result"] != "queued"]
        if not attempts:
            continue
        base = Path("runs/local-v338/generation") / r["arm"] / r["task"]
        steps = [
            e
            for e in map(json.loads, (base / "events.jsonl").read_text().splitlines())
            if e["kind"] == "step"
        ]
        ids = {rid: a for a in attempts for rid in steps[a["step"] - 1]["responses"]}
        for p in sorted(base.glob("calls/*/*/response.json")):
            resp = json.loads(p.read_bytes())
            if resp["id"] not in ids:
                continue
            a = ids[resp["id"]]
            for t in resp["choices"][0]["message"].get("tool_calls") or []:
                if t["function"]["name"] != "share":
                    continue
                tests.append(
                    (
                        dict(
                            task=r["task"],
                            arm=r["arm"],
                            step=a["step"],
                            failure=a["result"],
                            author=a["author"],
                        ),
                        json.loads(t["function"]["arguments"]),
                    )
                )
    assert len(tests) == 12
    for name in "AB":
        actor = Actor(task, name, True, folder, DEFAULT_MODEL)
        try:
            for row, args in sorted(tests, key=lambda pair: pair[0]["failure"] == "no_peer"):
                if name != row["author"]:
                    continue
                route = view(fixed(), name, 0, task["requirements"], False)
                if row["failure"] == "no_peer":
                    route = view(
                        dict(team=fixed()["team"][:1], integrator="A"),
                        "A",
                        1,
                        task["requirements"],
                        False,
                    )
                req = dict(peers=route["direct"], routing=route, mail=[], integrator="A")

                def replay_one(m, wire):
                    tools = schema(wire)
                    assert ("share" in tools) == bool(route["direct"])
                    if route["direct"]:
                        assert tools["share"]["properties"]["recipient"]["enum"] == route["direct"]
                        assert "recipient" not in tools["share"]["required"]
                    return answer("share", args)

                result = actor.turn(req, replay_one)
                if row["failure"] == "no_peer":
                    assert not result["outbox"] and "Tell B" not in route["context"]
                    row["new_result"] = "hidden_and_blocked"
                elif result["outbox"]:
                    assert not args.get("recipient")
                    assert result["outbox"][0]["recipient"] == route["direct"][0]
                    row["new_result"] = "unique_peer"
                else:
                    assert args.get("recipient") not in (None, "") or "replier" in args
                    retry = actor.turn(
                        req,
                        lambda m, w: answer(
                            "share",
                            dict(
                                message=args["message"],
                                attach_patch=args.get("attach_patch", False),
                            ),
                        ),
                    )
                    assert (
                        len(retry["outbox"]) == 1
                        and retry["outbox"][0]["recipient"] == route["direct"][0]
                    )
                    row["new_result"] = "blocked_then_corrected_fixture"
        finally:
            actor.close()
    return sorted([x for x, _ in tests], key=lambda x: (x["task"], x["arm"], x["step"]))


class Script:
    model = DEFAULT_MODEL
    budget = 5_000_000
    used = 0

    def __init__(self, arm):
        self.arm = arm
        self.count = {m: 0 for m in ("A", "B", "C", "OSA")}

    @property
    def remaining(self):
        return self.budget - self.used

    def __call__(self, m, w):
        self.used += 100
        tools = schema(w)
        if "record_analysis" in tools:
            assert "[Finding" not in str(w["messages"])
            return answer("record_analysis", {k: f"private_{m}" for k in FIELDS})
        self.count[m] += 1
        n = self.count[m]
        if m == "OSA":
            assert self.arm == "O" and "private_" not in str(w["messages"])
            state = json.loads(w["messages"][-1]["content"])
            if n == 1:
                assert state["organization"] is None
                plan = fixed()
                plan["team"][0]["contacts"] = []
                plan["team"].append(
                    dict(member="C", role="verify", contacts=[], scope=["R1"], check="entry")
                )
                return answer("organization", dict(choice="CHANGE", focus="coverage", **plan))
            if n == 2:
                assert state["channel_requests"] == [["A", "B"]]
                return answer(
                    "organization",
                    dict(choice="CHANGE", focus="information", priority="B", **fixed()),
                )
            return answer("organization", dict(choice="KEEP", focus="adequate"))
        ctx = w["messages"][-1]["content"]
        assert ctx.startswith("CURRENT ORGANIZATION")
        assert sum("CURRENT ORGANIZATION" in str(x.get("content", "")) for x in w["messages"]) == 1
        assert not any(f"private_{x}" in str(w["messages"]) for x in "ABC" if x != m)
        assert "channel" not in tools
        if m == "A":
            if n == 1 and self.arm == "O":
                assert "share" not in tools and tools["request_channel"]["properties"]["recipient"][
                    "enum"
                ] == ["B", "C"]
                return answer("request_channel", {"recipient": "B"})
            if n == 2:
                assert tools["share"]["properties"]["recipient"]["enum"] == ["B"]
                assert "request_channel" not in tools
            if "[Finding F1" in str(w["messages"]) and n == (2 if self.arm == "O" else 3):
                return answer(
                    "terminal",
                    dict(command="git apply /tmp/pws-share-*/*.patch && grep 42 audit_probe.py"),
                )
            if n >= 4:
                assert "share" not in tools and "request_channel" not in tools
                return answer("finish", dict(message="done"))
            return answer("terminal", dict(command="pwd"))
        if m == "C":
            assert n == 1
            return answer("terminal", dict(command="pwd"))
        if n == 1:
            return answer("terminal", dict(command="echo answer=42 > audit_probe.py"))
        if n == 2:
            return answer(
                "share",
                dict(
                    message="check candidate", attach_patch=True, requirement="R1", evidence="probe"
                ),
            )
        return answer("finish", dict(message="unchanged"))


def check(task, folder, arm):
    model = Script(arm)
    end = run(task, arm, model, folder)
    log = list(map(json.loads, (folder / "events.jsonl").read_text().splitlines()))
    findings = json.loads((folder / "shared.json").read_text())
    assert end["finished"] and end["digest"] == findings["F1"]["snapshot"]
    assert findings["F1"]["delivery_status"] == "in_worker_input" and not findings["F2"]["snapshot"]
    assert "+answer=42" in json.loads((folder / "prediction.json").read_text())["model_patch"]
    return dict(
        arm=arm,
        independent=sum(e["kind"] == "independent" for e in log),
        dispatch=model.count,
        changes=[e["dimensions"] for e in log if e["kind"] == "organization"],
        match=True,
        repeated_attachment=False,
    )


if __name__ == "__main__":
    task = public_task(PANEL, "django__django-11848")
    with TemporaryDirectory() as tmp:
        path = Path(tmp)
        try:
            cases = replay(task, path)
            results = [check(task, path / a, a) for a in ("K", "O")]
            print(json.dumps(dict(replay=cases, scripted=results, model_calls=0), indent=2))
        except BaseException:
            for log in path.rglob("*.log"):
                print(log, log.read_text(errors="replace")[-650:], file=__import__("sys").stderr)
            raise
