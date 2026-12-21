"""Closeout regression using pre-window tool surfaces and a real isolated SDK session."""

# ruff: noqa: E402
from copy import deepcopy
from contextlib import closing
from pathlib import Path
from hashlib import sha256
from tempfile import TemporaryDirectory
import json
import sys

ROOT = Path(__file__).resolve().parents[2]
STAGE = ROOT / "runs/v356r1-stage"
SOURCE = STAGE if STAGE.is_dir() else ROOT / "src"
sys.path[:0] = [str(SOURCE), str(ROOT / "tools")]
from proworksim_coding.actor import Actor
from proworksim_coding.runtime_contract import bind_surface, check_surface
from check_v339 import answer, DEFAULT_MODEL

OLD = ROOT / "runs/local-v356"
ART = ROOT / "artifacts/local-v356r1"
PHASES = ("owner_review", "last_opportunity")


def read(p):
    return json.loads(p.read_bytes())


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def route(wire, phase):
    ctx = wire["messages"][-1]["content"]
    header, common, body, guide = ctx.split("\n", 3)
    s = json.loads(body)
    c = s["capabilities"]
    s["coordination"].update(owner_window=True, delivery_phase=phase)
    return dict(
        context="\n".join([header, common, json.dumps(s), guide]),
        reliable=True,
        flow=True,
        direct=c["recipients"],
        reply_authors=c["replies"],
        reply_ids=list(c["replies"]),
        available_artifacts=c["apply_artifact"],
        requestable=[],
        requirements=list(s["public_quotes"]),
    )


def failure(folder):
    if not (folder / "interruption.json").exists() or (folder / "terminal.json").exists():
        return None
    events = read(folder / "timeline.json")
    if (
        len(events) < 2
        or events[-2]["event_type"] != "owner_window"
        or events[-1]["status"] != "INTERRUPTED"
    ):
        return None
    owner = events[-2]["actor"]
    log = folder / (owner + ".log")
    trace = log.read_text(errors="replace")
    if not any(
        "ValueError: " + name + " capability drift" in trace for name in ("reply", "attachment")
    ):
        return None
    # The failing request was rejected before model transport. Use the last accepted tools.
    for req in sorted(
        (folder / "calls" / owner).glob("*/request.json"), key=lambda x: -x.stat().st_mtime
    ):
        w = read(req)
        if w.get("tools"):
            break
    else:
        raise ValueError(folder)
    state = check_surface(w)
    assert owner == state["integrator"] == state["you"]
    cap = state["capabilities"]
    assert cap["replies"] or cap["apply_artifact"]
    for phase in PHASES:
        tools = deepcopy(w["tools"])
        body = bind_surface(route(w, phase), tools, None)
        projected = dict(messages=[dict(content=body)], tools=tools)
        assert check_surface(projected)["capabilities"] == cap
        # Reproduce the old overwrite, leaving the validator unchanged.
        head, common, payload, guide = body.split("\n", 3)
        bad = json.loads(payload)
        bad["next_action"] = guide
        projected["messages"][0]["content"] = "\n".join((head, common, json.dumps(bad), guide))
        try:
            check_surface(projected)
        except ValueError as exc:
            assert str(exc) in ("reply capability drift", "attachment capability drift")
        else:
            raise AssertionError("negative control accepted")
    return dict(
        task=folder.name,
        arm=folder.parent.name,
        owner=owner,
        remaining=events[-2]["remaining"],
        prior_request_sha256=digest(req),
        replies=len(cap["replies"]),
        attachments=len(cap["apply_artifact"]),
        reproduced=True,
        passed=list(PHASES),
    )


def sdk():
    folder = OLD / "generation/M0_356/django__django-11749"
    assert failure(folder)
    owner = "A"
    task = read(OLD / "opening/356" / folder.name / "boundary.json")["timeline"]["task"]
    req = next(
        read(p)
        for p in sorted(
            (folder / "calls" / owner).glob("*/request.json"), key=lambda x: -x.stat().st_mtime
        )
        if read(p).get("tools")
    )
    with (
        TemporaryDirectory() as tmp,
        closing(Actor(task, owner, True, Path(tmp), DEFAULT_MODEL)) as a,
    ):
        for phase in PHASES:
            r = route(req, phase)
            fid, peer = next(iter(r["reply_authors"].items()))

            def model(m, wire):
                s = check_surface(wire)
                assert s["coordination"]["delivery_phase"] == phase
                assert s["capabilities"]["replies"][fid] == peer
                if phase == "owner_review":
                    return answer(
                        "share",
                        dict(
                            recipient=peer,
                            reply_to=fid,
                            disposition="checked",
                            message="SDK fixture only.",
                        ),
                    )
                return answer("finish", dict(message="End fixture."))

            result = a.turn(
                dict(peers=r["direct"], integrator=owner, routing=r, mail=[], capture=True), model
            )
            if phase == "owner_review":
                (receipt,) = result["outbox"]
                assert receipt["details"]["reply_to"] == fid and receipt["recipient"] == peer
            else:
                assert result["status"] == "finished" and a.export()["tree"] == task["base_tree"]
    return dict(scripted=True, model_calls=0, reply_sent=True, finish_exported=True)


if __name__ == "__main__":
    cases = [
        r for folder in sorted((OLD / "generation/M0_356").iterdir()) if (r := failure(folder))
    ]
    print(json.dumps(dict(cases=cases, sdk=sdk() if "sdk" in sys.argv else None), indent=2))
