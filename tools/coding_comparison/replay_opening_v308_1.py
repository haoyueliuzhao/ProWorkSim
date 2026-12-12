"""Lossless opening repair. No provider, no worker action, no access to scores."""

from pathlib import Path
from copy import deepcopy
import sys
import json
from jsonschema import Draft202012Validator

sys.path.insert(0, str(Path(__file__).resolve().parent))
import opening_v308 as original
from prepare_v308 import old, DEST as BASE, GEN as INITIAL, TASKS, PANEL
from proworksim.model_policy import _strict_json

V = "osa-coordination-v308-1"
DEST = BASE.with_name(V)
GEN = INITIAL.with_name(V)
SPEC = deepcopy(original.SPEC)
for key in original.FIELDS:
    del SPEC["properties"][key]["maxLength"]
compile_graph = old.bind(original.compile_graph, SPEC=SPEC)


def recover(row):
    iid = row["instance_id"]
    pk = old.bind(old.packet, DEST=BASE)(row)
    checks = []
    first = None
    for phase in ("draft", "repair"):
        files = list(
            (INITIAL / "shared" / iid / "opening-api" / phase / "api").glob("*/http_response.raw")
        )
        if len(files) != 1:
            raise ValueError("Ambiguous planning record")
        f = files[0]
        orig = old.read(f.parent / "request.json")["payload"]["wire"]
        assert orig["tools"][0]["function"]["parameters"] == original.SPEC
        supplied = json.loads(orig["messages"][-1]["content"])
        supplied = supplied.get("public", supplied)
        assert supplied["issue"] == pk["issue"] and supplied["obligations"] == pk["obligations"]
        reply = old.read(f)
        tools = reply["choices"][0]["message"]["tool_calls"]
        if len(tools) != 1 or tools[0]["function"]["name"] != "plan_pair":
            raise ValueError("Wrong response")
        fields = _strict_json(tools[0]["function"]["arguments"])
        failures = list(Draft202012Validator(original.SPEC).iter_errors(fields))
        assert failures and all(e.validator == "maxLength" for e in failures)
        graph = compile_graph(pk, fields)
        main, peer = graph["packages"]
        assert (
            main["product"] == fields["owner_outcome"]
            and main["verify_behavior"] == fields["acceptance"]
        )
        assert peer["product"] == fields["mode"] + ": " + fields["distinct_question"]
        assert (
            peer["verify_behavior"] == fields["evidence_to_send"] + " " + fields["exchange_or_exit"]
        )
        checks.append(
            dict(
                phase=phase,
                sha256=old.digest(f),
                source=str(f.relative_to(old.ROOT)),
                old_limit_only=[list(e.path)[0] for e in failures],
                lengths={k: len(v) for k, v in fields.items()},
                graph_hash=old.identity(graph),
                tokens=reply["usage"]["total_tokens"],
            )
        )
        if phase == "draft":
            first = dict(
                graph=graph,
                fields=fields,
                graph_hash=old.identity(graph),
                status="reused_first_draft",
                tokens=reply["usage"]["total_tokens"],
                nanoyuan=0,
            )
    return first, checks


def replay():
    data = {}
    for row in old.read(PANEL)["rows"]:
        first, checks = recover(row)
        iid = row["instance_id"]
        data[iid] = checks
        old.freeze_file(DEST / "openings" / (iid + ".json"), first)
    assert set(data) == set(TASKS)
    old.freeze_file(
        DEST / "replay.json",
        dict(
            new_model_calls=0,
            selection="first draft for every task, never choose by outcome",
            native_compile="full product and verification strings retained, native field and graph limits",
            checks=data,
        ),
    )


if __name__ == "__main__":
    replay()
