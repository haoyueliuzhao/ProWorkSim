"""Opening wire smoke test using actual Qwen grammar. No model weights."""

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
from proworksim_coding.temporal import Timeline


def check(menu, good, bad):
    req = SimpleNamespace(
        tools=[ChatCompletionToolsParam(**op) for op in menu], tool_choice="required"
    )
    parser = object.__new__(SubmissionParser)
    tag = parser.get_structural_tag(req, reasoning=False, strict_level=ToolStrictLevel.FUNCTION)
    gr = Grammar.from_structural_tag(tag)

    def valid(args):
        entries = "".join(f"<parameter={k}>\n{v}\n</parameter>\n" for k, v in args.items())
        return accepts(
            gr,
            f"<tool_call>\n<function={menu[0]['function']['name']}>\n{entries}</function>\n</tool_call>",
        )

    result = [valid(good), valid(bad)]
    print(menu[0]["function"]["name"], result)
    assert result == [True, False]


t = Timeline(dict(requirements={"R1": "test"}, flow=True, reliable=True, contract_v354=True))
team = [
    dict(member="B", role="implement", angle="behavior"),
    dict(member="C", role="diagnose", angle="cause"),
]
check(contract(t), dict(team=json.dumps(team)), dict(team=json.dumps(team), integrator="A"))
check(
    contract(t, dict(team=team, integrator="B")),
    dict(B='{"check":"entry"}'),
    dict(B='{"check":"cause"}'),
)
