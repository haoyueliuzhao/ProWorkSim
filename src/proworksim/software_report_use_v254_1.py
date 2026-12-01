"""Track publicly identifiable report references while retaining addressed text outside the policy view."""

import json
import re

TESTS = {"run_tests", "run_patch_review_tests"}


def unique(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("duplicate key")
        obj[key] = value
    return obj


def report_objects(text):
    """Accept whole, line-start JSON objects, with optional surrounding ordinary prose."""
    decoder = json.JSONDecoder(object_pairs_hook=unique)
    offset = 0
    while m := re.search(r"(?m)^[ \t]*(?=\{)", text[offset:]):
        start = offset + m.end()
        try:
            obj, end = decoder.raw_decode(text, start)
        except ValueError:
            return  # do not salvage nested fields from malformed objects
        if not text[end:].split("\n", 1)[0].strip() and isinstance(obj, dict):
            yield obj
        offset = end


class ReportUse:
    def __init__(self):
        self.receipts = {}
        self.messages = {}

    def observe(self, step, o, contracts, activation):
        receipts = self.receipts
        messages = self.messages
        d = o.get("decision") or {}
        args = d.get("arguments", {})
        action = d.get("action")
        actor = o.get("worker_id")
        reply = o.get("response") or {}
        r = reply.get("result") or {}
        if not reply.get("ok"):
            return
        src = r.get("source_reference")
        executed = action in TESTS and r.get("executed") and r.get("command_executed", True)
        if src and (executed or action == "read_file"):
            for ident in (r.get("report_id"), reply.get("command_id")):
                if ident:
                    receipts[actor, ident] = (action, src)
        if action == "send_message" and r.get("message_sequence"):
            seq = r["message_sequence"]
            for b in report_objects(args["body"]):
                c = contracts.get(str(b.get("decision_key")))
                req = b.get("requirement_id")
                ev = receipts.get((actor, str(b.get("evidence_id"))))
                if not c or step <= activation.get(c["decision_key"], float("inf")):
                    continue
                if not (
                    c["producer"] == actor
                    and c["recipient"] == r["recipient"]
                    and c["work_package"] == r["task_id"]
                    and req in c["requirements"]
                    and ev
                    and ev[1] == c["target"]
                    and (c["role"] not in {"verify", "regression_auditor"} or ev[0] in TESTS)
                    and all(isinstance(b.get(k), str) and b[k].strip() for k in c["fields"])
                ):
                    continue
                msg = messages.setdefault(
                    seq,
                    dict(
                        sequence=seq,
                        producer=actor,
                        recipient=c["recipient"],
                        formed=step,
                        claims=[],
                        reads=[],
                        uses=[],
                        same_version_accepted=[],
                    ),
                )
                msg["claims"].append(
                    dict(
                        contract=c["decision_key"],
                        requirement=req,
                        source=c["target"],
                        receipt=b["evidence_id"],
                        role=c["role"],
                    )
                )
        if action == "read_work_event":
            msg = messages.get(r.get("sequence"))
            if msg and actor == msg["recipient"]:
                msg["reads"].append(step)
        if action in {"work_note", "fix_patch", "submit_integration"}:
            text = " ".join(
                x
                for x in (args.get("body"), args.get("message"), args.get("text"))
                if isinstance(x, str)
            )
            for seq in {int(x) for x in re.findall(r"(?<!\w)msg:(\d+)\b", text)}:
                msg = messages.get(seq)
                if not msg or actor != msg["recipient"]:
                    continue
                msg["uses"].append(dict(step=step, action=action))
                if action in {"fix_patch", "submit_integration"} and any(
                    c["source"] == src for c in msg["claims"]
                ):
                    msg["same_version_accepted"].append(step)
