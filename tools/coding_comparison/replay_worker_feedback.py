"""Replay old managed requests without any model or scoring access."""

import sys
from pathlib import Path
import json
from collections import Counter

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jsonschema import Draft202012Validator
from audit_solo_v330 import folder, read, ROOT
from proworksim import software_worker_feedback as fb
from proworksim.software_organization_v042 import test_result_page


def one(task):
    d = folder(330, "S", task)
    ep = d / "episode"
    actions = read(ep / "boundary.json")["outcomes"]
    calls = [c for c in read(d / "local-calls.json") if c["role"] == "worker"]

    def request(i):
        return read(ep / "api" / calls[i]["request"] / "http_request.raw")

    final = request(-1)
    body = json.loads(final["messages"][-1]["content"])
    current = body["decision_context"]["workspace"]
    entry = read(ep / "actor/create-intent.json")["configuration"]["public_test_entry"]
    counts = Counter()
    targets = []
    receipts = []
    failure = None
    start = None
    paths = set()
    for i, r in enumerate(actions):
        act = r.get("decision") or {}
        name = act.get("action")
        response = r.get("response") or {}
        if response.get("ok") and name in ("replace_file", "create_file", "write_file"):
            paths.add(act["arguments"]["path"])
        if r["status"] == "model_format_feedback":
            raw = read(ep / "api" / calls[i]["request"] / "http_response.raw")
            funcs = raw["choices"][0]["message"].get("tool_calls") or []
            if len(funcs) != 1:
                continue
            fn = funcs[0]["function"]
            if fn["name"] != "read_file":
                continue
            args = json.loads(fn["arguments"])
            tools = fb.read_schema(request(i)["tools"])
            schema = next(
                x["function"]["parameters"] for x in tools if x["function"]["name"] == "read_file"
            )
            if Draft202012Validator(schema).is_valid(args):
                assert args["max_lines"] > 180 and fb.page_request(args)["max_lines"] == 180
                counts["large_reads_admitted"] += 1
                if start is None:
                    start = read(ep / "actor/initial-tree.json")
                if args["path"] not in start["files"] and args["path"] not in paths:
                    counts["missing_read_path"] += 1
            else:
                counts["still_invalid_reads"] += 1
        if name != "run_tests":
            continue
        if not response.get("ok"):
            if start is None:
                start = read(ep / "actor/initial-tree.json")
            hints = fb.target_candidates(entry, start, act["arguments"]["selection"], sorted(paths))
            targets.append(dict(step=i + 1, options=hints))
            continue
        t = response["result"]["versioned_test"]
        receipts.append(t)
        if (
            t["diagnostic"]["state"] == "SETUP_ERROR"
            and t["source_reference"] == current["version"]
        ):
            state = read(ep / "prepared/world/control/state.json")
            record = state["projects"]["SOFTWARE27"]["software"]["test_reports"][t["test_id"]]
            original = t["execution_status"]
            if start is None:
                start = read(ep / "actor/initial-tree.json")
            fb.annotate(
                t,
                record["visible_result"]["public_execution"],
                sorted(paths),
                record,
                entry=entry,
                tree=start,
            )
            assert not t["executed_case_count"] and t["execution_status"] == original
            note = t["diagnostic"]["failure_hints"]
            for item in note["examples"]:
                locate = item["read_test_result"]
                page = test_result_page(record, locate["cursor"])["page"]
                assert item["test"].split(".")[-1] in page["text"]
            failure = t["diagnostic"]
            for saved in body["decision_context"]["verification_review"]["diagnostics"]:
                if saved["sequence"] == t["test_sequence"]:
                    saved.update(failure)
    # Rebuild the final card with the original source identities, never the official outcomes.
    ref = current["version"]
    exact = next(
        (t for t in reversed(receipts) if t["source_reference"] == ref), dict(source_reference=ref)
    )
    fb.render(final, body, True, 5000000, receipts, exact)
    card = json.loads(final["messages"][-1]["content"])["decision_context"]
    assert "send_message" not in final["messages"][0]["content"] and "message_routes" not in card
    if failure:
        assert failure["state"] == "INCOMPLETE_REPORT"
        assert any(
            "test_do_nothing_qscount" in str(ex.get("suggested_selection"))
            for ex in failure["failure_hints"]["examples"]
        )
        assert "test_do_nothing_qscount" in str(card)
    return dict(
        task=task,
        reads=counts,
        invalid_test_requests=targets,
        review=card["before_submission"],
        failure_hints=failure.get("failure_hints") if failure else None,
    )


if __name__ == "__main__":
    output = [one(t) for t in read(ROOT / "artifacts/local-v330/protocol.json")["pilot"]]
    print(
        [
            (r["task"], dict(r["reads"]), [v["options"] for v in r["invalid_test_requests"]])
            for r in output
        ]
    )
    (ROOT / "artifacts/worker-feedback-r1/replay.json").write_text(
        json.dumps(output, indent=2) + "\n"
    )
