"""CPU test with the frozen local vLLM and XGrammar packages. No weights or generation."""

# ruff: noqa: E402
from pathlib import Path
import sys
import json
from types import SimpleNamespace

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
sys.path[:0] = [
    str(HERE.parent),
    str(ROOT / "runs/software-benchmark-v054/ref-venv/lib/python3.12/site-packages"),
    str(ROOT / "src"),
]
from submission_parser_v320 import SubmissionParser
from vllm.tool_parsers.structural_tag_registry import ChatCompletionToolsParam
from vllm.tool_parsers.tool_strict_level import ToolStrictLevel
from xgrammar import Grammar
from xgrammar.testing import _is_grammar_accept_string as accepts
from proworksim_coding.decision_contract import contract
from proworksim_coding.flow_runtime import restore


def check(menu):
    request = SimpleNamespace(
        tools=[ChatCompletionToolsParam(**op) for op in menu], tool_choice="required"
    )
    parser = object.__new__(SubmissionParser)
    tag = parser.get_structural_tag(request, reasoning=False, strict_level=ToolStrictLevel.FUNCTION)
    grammar = Grammar.from_structural_tag(tag)
    keep = "<tool_call>\n<function=KEEP>\n"
    end = "\n</function>\n</tool_call>"
    if {op["function"]["name"] for op in menu} >= {"CHANGE_STRUCTURE", "SET_SCHEDULE"}:
        joint = (
            '<tool_call>\n<function=CHANGE_STRUCTURE>\n<parameter=team>\n[{"member":"B","check":"entry"}]\n</parameter>'
            + end
            + "\n<tool_call>\n<function=SET_SCHEDULE>\n<parameter=next_member>\nA\n</parameter>"
            + end
        )
        assert accepts(grammar, joint), joint
    return dict(
        empty=accepts(grammar, keep + end),
        extra=accepts(grammar, keep + "<parameter=pause>\n[]\n</parameter>" + end),
    )


p = next((ROOT / "runs/local-v353/opening/320").glob("*/boundary.json"))
t, *_ = restore(json.loads(p.read_bytes()))
t.task.update(contract_v354=True)
out = {}
for arm in ["G01", "G10", "G11"]:
    t.task["factor"] = arm
    out[arm] = check(contract(t))
    assert out[arm] == dict(empty=True, extra=False), out
old = json.loads((ROOT / "artifacts/local-v353-review/prompts.json").read_bytes())
out["old_G10"] = check(old["samples"]["osa_tools/G10"]["value"])
out["G11"]["two_calls"] = True
assert out["old_G10"]["extra"]
print(json.dumps(out, indent=2))
