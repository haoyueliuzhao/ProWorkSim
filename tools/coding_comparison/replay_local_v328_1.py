"""Freeze paired one-step probes using only public, pre-action context. Never execute a sampled action."""

from copy import deepcopy
from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import local_inference_v318 as local
from audit_local_v321 import parse_call
from run_local_v328 import CUTS, GEN, ROOT, boundary, digest, read

WORK = ROOT / "runs/local-v328r1"
ART = ROOT / "artifacts/local-v328r1"
WORKERS = {
    ("13328", "KEEP"): [18],
    ("13328", "CHANGE"): [12, 21, 27, 33, 36],
    ("10614", "CHANGE"): [55],
    ("13647", "CHANGE"): [44],
}


def store(task, step, label, before, after):
    dst = WORK / "requests" / label
    dst.mkdir(parents=True, exist_ok=True)
    assert before["tools"] == after["tools"] and before["chat_template_kwargs"]["enable_thinking"]
    pair = {}
    for tag, wire in [("old", before), ("new", after)]:
        path = dst / (tag + ".json")
        if path.exists():
            assert read(path) == wire
        else:
            local.dump(path, wire)
        pair[tag] = digest(path)
    return dict(label=label, task=task, step=step, requests=pair, output_cap=before["max_tokens"])


def add_hint(wire, hint, team):
    for m in reversed(wire["messages"]):
        if m["role"] != "tool" or "replacement_not_unique" not in m.get("content", ""):
            continue
        data = json.loads(m["content"])
        if data["error"]["rejection"]["code"] != "replacement_not_unique":
            continue
        data["error"]["message"] = team.edit_message(hint)
        data["error"]["rejection"]["context"]["newline_hint"] = hint
        m["content"] = team.compact(data)
        return
    raise ValueError("Original feedback missing")


def history(task, arm, points, team):
    d = GEN / arm / task
    ep = d / "episode"
    members = read(ep / "restored.json")["versions"]
    out = read(ep / "boundary.json")["outcomes"]
    calls = [c for c in read(d / "local-calls.json") if c["role"] == "worker"]
    ledger = [json.loads(line) for line in (ep / "follow-through.jsonl").read_text().splitlines()]
    raw = [json.loads(line) for line in (ep / "actor/case-stream.jsonl").read_text().splitlines()]
    receipts = []
    journals = {}
    hints = {}
    samples = []
    for v, x, c in zip(ledger, out, calls, strict=True):
        n = v["step"]
        if n > max(points):
            break
        who = v["worker"]
        assert c["member"] == who
        f = ep / "api" / c["request"]
        if n in points:
            wire = read(f / "http_request.raw")
            shown = deepcopy(wire)
            hint = hints.pop(who, None)
            if hint:
                add_hint(shown, hint, team)
            review = team.evidence(receipts, journals, who, members[who])
            body = team.worker_view(shown, review)
            ctx = body["decision_context"]
            assert ctx["workspace"]["version"] == members[who]["source_reference"]
            label = task.split("-")[-1] + "-" + arm + "-" + str(n)
            samples.append(
                dict(
                    **store(task, n, label, wire, shown), member=who, review=review, edit_hint=hint
                )
            )
        tool, args = parse_call(read(f / "http_response.raw"))
        resp = x.get("response") or {}
        r = resp.get("result") or {}
        if tool == "replace_file" and not resp.get("ok") and "\\n" in args["old"]:
            ref = members[who]["source_reference"]
            path = ep / "prepared/world/control/versions" / ref["object_id"] / ref["version_id"]
            text = read(next(path.glob("*.json")))["files"][args["path"]]
            hint = team.escape_hint(text, args["old"])
            if hint:
                hints[who] = hint
        if tool in {
            "replace_file",
            "write_file",
            "create_file",
            "delete_file",
            "integrate_patch",
            "rename_file",
        } and resp.get("ok"):
            members[who] = {
                k: r[k] for k in ("source_reference", "files_sha256", "entry_metadata_sha256")
            }
        if tool == "run_tests" and resp.get("ok"):
            t = r["versioned_test"]
            # Consume only the closed test at this step. Do not select cases
            # by a later outcome or include the offline grading report.
            matches = [
                a
                for a in raw
                if a["member"] == who
                and a["tree"] == t["tree_hash"]
                and a["selection"] == t["selection"]
                and a["source"] == t["source_reference"]
            ]
            if matches:
                assert len({a["call"] for a in matches}) == 1
            journals[str(t["test_sequence"])] = dict(
                passed=[a["node"] for a in matches if a["status"] == "passed"],
                failed={a["node"]: {} for a in matches if a["status"] in ("failed", "error")},
            )
            receipts.append(t)
    return samples


def replay():
    from proworksim import software_team_v328_1 as team

    samples = []
    for task, cut in CUTS.items():
        for (suffix, arm), points in WORKERS.items():
            if task.endswith("-" + suffix):
                samples.extend(history(task, arm, points, team))
        cp = boundary(task)
        ep = cp.parents[1]
        step = cut["step"]
        # First request only. Keep the original menu and omit any corrective follow-up.
        state = read(ep / "decisions" / f"{step:04d}" / "state.json")
        for call in read(ep.parent / "local-calls.json"):
            if call["role"] != "osa":
                continue
            before = read(ep / "osa-api" / call["request"] / "http_request.raw")
            body = json.loads(before["messages"][-1]["content"])
            if body["project"]["trigger"]["step"] != step:
                continue
            trace = read(ep / "decisions" / f"{step:04d}" / "assessment.json")
            assert set(trace[0]["menu"]["available"]) == set(body["choices"])
            frame = team.responsibilities(state)
            after = team.advise(before, frame)
            samples.append(
                dict(
                    **store(task, step, task.split("-")[-1] + "-OSA-" + str(step), before, after),
                    member="osa",
                    available=len(body["choices"]),
                )
            )
            break
    by_id = {x["label"]: x for x in samples}
    assert len(by_id) == 11
    for name in ["13328-KEEP-18", "13328-CHANGE-21"]:
        assert by_id[name]["edit_hint"]["line"] > 0
    for step, relation in [
        (27, "CURRENT_FAILED"),
        (33, "SAME_CONTENT_FAILED"),
        (36, "EARLIER_FAILURE_RECHECK"),
    ]:
        card = by_id["13328-CHANGE-" + str(step)]["review"]
        risk = card["risks"][0]
        assert risk["relation"] == relation and risk["contrast"]["pass_to_failure"] == 7
        assert card["current_tested"] == (step == 27)
    doc = dict(
        scope="v328.1 fixed-input decision probes, no submitted edits or grades. Worker frames use preceding public receipts only. OSA gets the archived first public menu from v327. Every input has one old and one revised request. No retries.",
        metadata=samples,
        sources={
            p.name: digest(p)
            for p in [
                Path(__file__),
                Path(team.__file__),
                Path(__file__).with_name("run_probes_v328_1.py"),
            ]
        },
    )
    dest = ART / "plan.json"
    if dest.exists():
        assert read(dest) == doc
    else:
        local.dump(dest, doc)
    print("Frozen pairs", len(samples))


def sdk_check():
    import local_tools_v320 as tools

    tools.install(local, 0, max_replicas=4)
    local.VERSION = "local-v328r1"
    local.configure("Q")
    import check_local_v318 as sdk
    from check_local_v327 import Scenario
    from proworksim import software_team_v328_1 as team
    from types import SimpleNamespace

    class Trial(Scenario):
        def action(self, member, wire):
            assert (
                "regression_review"
                in json.loads(wire["messages"][-1]["content"])["decision_context"]
            )
            return super().action(member, wire)

        def control(self, w, rt, result):
            assert isinstance(w, team.World)
            super().control(w, rt, result)

    t = Trial(team.base)
    t.team = SimpleNamespace(
        Strategy=team.Strategy, workflow=lambda s, spec, unused, n: team.workflow(s, spec, n)
    )
    sdk.test("Q", submit=True, scenario=t)


if __name__ == "__main__":
    ART.mkdir(exist_ok=True)
    if sys.argv[1:] == ["sdk"]:
        sdk_check()
    else:
        replay()
