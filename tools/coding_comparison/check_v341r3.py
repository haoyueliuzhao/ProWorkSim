"""Reproduce B8 feedback defects with real SDK actors, but no inference or scoring."""

from pathlib import Path
from tempfile import TemporaryDirectory
import json
import os
import sys

# ruff: noqa: E402  -- run directly against the active checkout.

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [
    str(ROOT / "tools"),
    str(Path(__file__).resolve().parent),
    str(ROOT / "src"),
]
from check_v339 import answer, DEFAULT_MODEL
from points_v341 import old, point
from native_v339 import read, write
from proworksim_coding.coordination_window import Window
from proworksim_coding.continuation import resume
from proworksim_coding.windows import PROMPT, MEANING

ART = ROOT / "artifacts/local-v341r3"


def previous():
    folder = ROOT / "runs/local-v341r2/generation"
    refs = {}
    for f in folder.glob("*/django__django-11400/calls/B/*/response.json"):
        r = read(f)
        if r["id"] in {"chatcmpl-b97ead1fea4aa603", "chatcmpl-8176d8010e43c253"}:
            call = r["choices"][0]["message"]["tool_calls"][0]["function"]
            refs[call["name"]] = json.loads(call["arguments"])
    assert set(refs) == {"share", "terminal"}
    return refs


class Script:
    model = DEFAULT_MODEL

    def __init__(self, mode, refs):
        self.mode = mode
        self.refs = refs
        self.remaining = 1317663
        self.used = 0
        self.actions = []
        self.rows = []
        self.preview = {}

    def __call__(self, m, w):
        self.remaining -= 100
        self.used += 100
        if not w.get("tools"):
            stub = answer("unused", {})
            stub["choices"] = [
                dict(
                    index=0,
                    finish_reason="stop",
                    message=dict(role="assistant", content="Scripted SDK control."),
                )
            ]
            return stub
        tools = {a["function"]["name"]: a["function"] for a in w["tools"]}
        self.actions.append(m)
        n = self.actions.count(m)
        material = json.loads(w["messages"][-2]["content"].split("\n", 1)[1])
        ctx = w["messages"][-1]["content"]
        state = json.loads(ctx.split("\n")[2])
        coord = state["coordination"]
        entry = material["public_tests"]
        assert entry["runner"] == "django" and "admin_filters" not in entry["command"]
        assert "F6" not in state["pending_handoffs"] and "request_channel" not in tools
        assert len(self.actions) < 13
        self.rows.append(
            dict(
                member=m,
                turn=n,
                local_tree=material["checkout_tree"],
                available_patches=list(material.get("received_patches", {})),
                priority=coord.get("priority", {}).get("finding"),
            )
        )
        if self.mode == "runner" and (
            (m == "B" and n == 4) or (m == "A" and "[Finding F9" in str(w["messages"]))
        ):
            self.preview[m] = dict(
                organization=ctx.split("\n")[:2] + ctx.split("\n")[3:],
                public_tests=entry,
                priority=coord.get("priority"),
                review=coord.get("review"),
                expected_output=state["expected_output"],
                convention=coord["convention"],
                patch_note=material.get("patch_note"),
                candidates=coord.get("candidate_checks"),
                reports=coord.get("peer_reports"),
            )
            if m == "B":
                assert state["next_action"] == coord["priority"]["action"]
                self.preview["share"] = tools["share"]
                self.preview["terminal_description"] = tools["terminal"]["description"]
        if m == "B":
            ref = material["received_patches"]["F8"]
            assert ref["file"] and "reply_to" in tools["share"]["parameters"]["properties"]
            if self.mode == "claim" and n == 1:
                return answer("share", self.refs["share"])
            if self.mode == "probe" and n == 1:
                return answer("terminal", self.refs["terminal"])
            if self.mode == "runner":
                review = coord["review"]
                assert (review["reviewer"], review["recipient"], review["target"]) == (
                    "B",
                    "A",
                    ref["tree"],
                )
                assert state["expected_output"] == state["package"]["expected_product"]
                if n == 1:
                    assert not ref["matches_checkout"]
                    return answer(
                        "terminal", dict(command=entry["command"] + " admin_filters", timeout=120)
                    )
                if n == 2:
                    assert (
                        coord["your_last_observation"]["status"] == "passed"
                        and not coord["your_last_observation"]["on_current_candidate"]
                    )
                    return answer("terminal", dict(command="git apply " + ref["file"]))
                if n == 3:
                    assert ref["matches_checkout"]
                    return answer(
                        "terminal", dict(command=entry["command"] + " admin_filters", timeout=120)
                    )
            if (self.mode == "runner" and n == 4) or (self.mode == "probe" and n == 2):
                assert coord["priority"]["finding"] == "F8"
                return answer(
                    "share",
                    dict(
                        message="Scripted counterexample report",
                        recipient="A",
                        reply_to="F8",
                        version=ref["tree"],
                        disposition="rejected",
                    ),
                )
        else:
            assert "received_patches" not in material
            self.rows[-1]["public_checks"] = {
                k: [r["status"] for r in rs] for k, rs in coord["candidate_checks"].items()
            }
            if self.mode == "runner" and n < 3:
                return answer("terminal", dict(command="pwd"))
            if "[Finding F9" in str(w["messages"]):
                self.received = coord["peer_reports"]["F9"]
                self.visible = coord["candidate_checks"]
        return answer("finish", dict(message="End scripted control"))


def run(mode, refs):
    t, left = point("B8")
    states = {m: read(old.SAVE / "B8" / (m + ".json"))["state"] for m in t.package}
    script = Script(mode, refs)
    start = len(t.events)
    option = "return_B" if mode == "runner" else None
    ctrl = Window()
    with TemporaryDirectory() as folder:
        end = resume(t, states, [], script, Path(folder) / mode, option, coordinator=ctrl)
    if option:
        assert ctrl.state == "ACTIVE"
    tail = t.events[start:]
    checks = [e for e in tail if e["event_type"] == "check_result"]
    print(mode, script.actions, [(x["status"], x["tests"]) for x in checks], flush=True)
    assert (
        end["finished"]
        and end["tree"] == states["A"]["candidate"]["tree"]
        and not any(e["event_type"] == "verified" and e["status"] == "current" for e in tail)
    )
    assert t.messages["F9"]["seen"]
    received = script.received
    if mode == "claim":
        assert (
            received["claimed_version"] != received["sending_tree"]
            and received["evidence"]["basis"] == "no_recorded_run"
            and not script.visible
        )
    if mode == "runner":
        assert received["evidence"]["basis"] == "failures_observed"
        assert script.visible["B"][0]["errors"] == 5
        assert {"A", "B"} <= script.preview.keys()
        write(
            ART / "prompt-preview.json",
            dict(
                scripted_sdk_excerpt=script.preview,
                osa_static_only=dict(system=PROMPT, definitions=MEANING),
            ),
        )
        assert (
            script.visible["B"][0]["status"] == "failed" and script.visible["B"][0]["tests"] == 32
        )
    if mode == "probe":
        assert (
            checks[0]["exit_code"] == 0
            and checks[0]["status"] == "possible_error"
            and not script.visible
        )
        assert received["evidence"]["basis"] == "no_confirmed_cases"
    return dict(
        operation=option or "KEEP",
        actions=script.rows,
        checks=checks,
        received=received,
        integrator_checks=script.visible,
        presented=t.messages["F9"]["seen"],
        unchanged=True,
    )


if __name__ == "__main__":
    os.umask(0o077)
    from concurrent.futures import ThreadPoolExecutor

    refs = previous()
    ART.mkdir(exist_ok=True)
    with ThreadPoolExecutor(3) as pool:
        jobs = {m: pool.submit(run, m, refs) for m in ("runner", "claim", "probe")}
        results = {m: f.result() for m, f in jobs.items()}
    write(ART / "sdk.json", dict(scripted=True, model_calls=0, results=results))
