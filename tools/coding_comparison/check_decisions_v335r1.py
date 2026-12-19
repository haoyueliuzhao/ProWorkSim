"""Exercise the local Qwen XML grammar, parser and controller without inference."""

from collections import Counter
from pathlib import Path
import json
import sys
import subprocess
from copy import deepcopy

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_local_v335 as pilot  # noqa: E402
from jsonschema import ValidationError  # noqa: E402

if __name__ != "__main__" or sys.argv[1:] != ["grammar"]:
    from proworksim import software_team_v335r1 as team
    from proworksim.software_benchmark_ref_host_v061 import launch_spec

    OUT = ROOT / "artifacts" / team.VERSION
CASES = []


def grammar_test(spec, examples):
    CASES.append([spec, examples])
    return len(examples)


def xml_check(spec, examples):
    from xgrammar.testing import _json_schema_to_ebnf, _is_grammar_accept_string
    from vllm.parser.qwen3 import _qwen3_arg_converter
    from vllm.parser.engine.parser_engine import ParserEngine

    rules = _json_schema_to_ebnf(spec, json_format="qwen_xml")
    for fields, expected in examples:
        xml = "\n".join(
            "<parameter="
            + k
            + ">\n"
            + (v if isinstance(v, str) else json.dumps(v))
            + "\n</parameter>"
            for k, v in fields.items()
        )
        assert _is_grammar_accept_string(rules, xml) == expected, fields
        if expected:
            args = json.loads(_qwen3_arg_converter(xml, False))
            ParserEngine._coerce_dict(args, spec["properties"])
            assert args == fields, (args, fields)
    return len(examples)


def reply(args):
    return dict(
        choices=[
            dict(
                finish_reason="tool_calls",
                message=dict(
                    tool_calls=[
                        dict(function=dict(name="organization", arguments=json.dumps(args)))
                    ]
                ),
            )
        ]
    )


def mid():
    # All available closed primary dynamic sessions at the time of the check.
    rows = Counter()
    for ep in sorted((pilot.WORK / "generation/Q-D").glob("*/episode")):
        if not (ep / "result.json").exists():
            continue
        for path in (ep / "osa-api").glob("*/http_request.raw"):
            wire = pilot.read(path)
            params = wire["tools"][0]["function"]["parameters"]["properties"]
            spec = team.request(wire)["tools"][0]["function"]["parameters"]
            choices = params["choice"]["enum"]
            assert set(choices) == set(json.loads(wire["messages"][-1]["content"])["choices"]) | {
                "KEEP",
                "ABSTAIN",
            }
            plans = [k for k in choices if k not in {"KEEP", "ABSTAIN"}]
            assert set(plans) == set(
                spec["properties"]["decision"]["anyOf"][-1]["properties"]["choice"]["enum"]
            )
            rows["menus"] += 1
            rows["offered_ids"] += len(plans)
            if rows["menus"] > 1:
                continue
            valid = dict(choice=plans[0], gap="uncovered obligation", gain="verification")
            decisions = [
                (dict(choice="KEEP"), True),
                (dict(choice="ABSTAIN"), True),
                (valid, True),
                (dict(valid, gain="none"), False),
                (dict(valid, capacity="covered"), False),
                (dict(valid, gap="adequate"), False),
                (dict(valid, choice="not_offered"), False),
                (dict(valid, choice="KEEP"), False),
                (dict(choice=plans[0]), False),
            ]
            examples = [(dict(decision=d, review="handoff outcome"), ok) for d, ok in decisions]
            examples.append((dict(decision=valid, review="never"), False))
            rows["mid_grammar_examples"] = grammar_test(spec, examples)
            for ex, ok in examples:
                try:
                    raw = team.unpack(reply(ex), spec)
                    assert ok and raw["choice"] == ex["decision"]["choice"]
                except ValidationError:
                    assert not ok
            normal = reply(examples[2][0])
            for field in ("length", "duplicate", "wrong", "multiple"):
                fail = deepcopy(normal)
                opt = fail["choices"][0]
                calls = opt["message"]["tool_calls"]
                fn = calls[0]["function"]
                if field == "length":
                    opt["finish_reason"] = "length"
                elif field == "multiple":
                    calls.append(deepcopy(calls[0]))
                elif field == "wrong":
                    fn["name"] = "other"
                else:
                    fn["arguments"] = '{"decision": {},' + fn["arguments"][1:]
                try:
                    team.unpack(fail, spec)
                except ValueError:
                    rows["rejected_envelope"] += 1
                else:
                    raise AssertionError(field)
    assert rows["menus"]
    return rows


def opening():
    import run_local_v335r1 as revised

    run = revised.configure(0, 318)
    task = run.TASKS[0]
    pk = run.b.packet(run.ROWS[task])
    wire = team.start_wire(pk, run.b.scope(task))
    spec = wire["tools"][0]["function"]["parameters"]
    sizes = Counter()
    # Every public roster string must compile to a graph with that actual member count.
    for form in spec["properties"]["team"]["anyOf"]:
        options = form["properties"]
        for duty in options["duty"]["enum"]:
            for scope in options["scope"]["enum"]:
                for support in options["support"]["enum"]:
                    choice = dict(team=dict(duty=duty, scope=scope, support=support), first=team.A)
                    graph = team.construct(pk, run.b.r.base.graph(pk), choice)
                    assert len(graph["members"]) == (2 if support == "pair" else 2 + len(support))
                    sizes[len(graph["members"])] += 1
    sample = dict(duty="partner_implements", scope="both", support="pair")
    examples = [
        (dict(team=ex, first=team.A), ok)
        for ex, ok in (
            (sample, True),
            (dict(sample, support="I"), True),
            (dict(sample, support="GF"), True),
            (dict(sample, duty="parallel_implementation"), False),
            (dict(sample, support="C"), False),
            (dict(sample, support="J"), False),
            (dict(sample, support="GH"), False),
        )
    ]
    length = run.local.estimate("Q", wire)
    assert length < run.local.INPUT
    return dict(
        opening_tokens=length,
        previous_tokens=run.local.estimate("Q", team.previous.start_wire(pk, run.b.scope(task))),
        sizes=sizes,
        opening_grammar_examples=grammar_test(spec, examples),
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["grammar"]:
        for spec, examples in json.load(sys.stdin):
            xml_check(spec, examples)
        sys.exit(0)
    result = dict(opening=opening(), dynamic=mid(), model_calls=0)
    cmd, env = launch_spec([Path(__file__).resolve(), "grammar"])
    env.update(OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1")
    subprocess.run(cmd, env=env, input=json.dumps(CASES), text=True, check=True)
    print(result)
    OUT.mkdir(exist_ok=True, parents=True)
    (OUT / "decision-validation.json").write_text(json.dumps(result, indent=2) + "\n")
