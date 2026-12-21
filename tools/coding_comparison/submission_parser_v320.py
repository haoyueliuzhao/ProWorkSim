"""Process-local vLLM plugin. Exact XML bodies for explicitly argumentless operations."""

from vllm.tool_parsers.abstract_tool_parser import ToolParserManager
from vllm.tool_parsers.qwen3_engine_tool_parser import Qwen3EngineToolParser
from xgrammar.structural_tag import ConstStringFormat, TagFormat
from pydantic import BaseModel

PREFIX = "<tool_call>\n<function=submit_integration>\n"
END = "\n</function>\n</tool_call>"


def pin_submission(tag, prefix=PREFIX):
    found = 0

    def visit(node):
        nonlocal found
        if isinstance(node, TagFormat) and node.begin == prefix:
            schema = getattr(node.content, "json_schema", None)
            if not (
                isinstance(schema, dict)
                and schema.get("type") == "object"
                and schema.get("properties") == {}
                and schema.get("additionalProperties") is False
                and not schema.get("required")
                and node.end == END
            ):
                raise ValueError("Unexpected nullary schema")
            # One fixed newline rather than unconstrained whitespace inside an empty object.
            node.content = ConstStringFormat(value="\n")
            node.end = END[1:]
            found += 1
        elif isinstance(node, BaseModel):
            for name in type(node).model_fields:
                visit(getattr(node, name))
        elif isinstance(node, (tuple, list)):
            for item in node:
                visit(item)

    visit(tag)
    if found != 1:
        raise ValueError("No unique nullary tag")
    return tag


class SubmissionParser(Qwen3EngineToolParser):
    def get_structural_tag(self, request, **kwargs):
        tag = super().get_structural_tag(request, **kwargs)
        if any(
            getattr(getattr(t, "function", None), "name", None) == "submit_integration"
            for t in request.tools or []
        ):
            return pin_submission(tag)
        for t in request.tools or []:
            fn = getattr(t, "function", None)
            if (
                getattr(fn, "name", None) == "KEEP"
                and getattr(fn, "strict", None) is True
                and fn.parameters
                == {
                    "type": "object",
                    "properties": {},
                    "required": [],
                    "additionalProperties": False,
                }
            ):
                return pin_submission(tag, "<tool_call>\n<function=KEEP>\n")
        return tag


ToolParserManager.register_module(name="pws_v320", module=SubmissionParser)
