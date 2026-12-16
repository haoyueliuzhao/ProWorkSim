"""Summarize fixed-prefix first responses; inspect proposed edits without applying them."""

from collections import Counter
import re
import json
from replay_local_v328_1 import WORK, ART, GEN, read, digest


def inspect(site, tag):
    label = site["label"]
    d = WORK / "responses" / label / tag
    note = read(d / "record.json")
    if not note or note.get("error"):
        return dict(error=(note or {}).get("error", "pending"))
    before = WORK / "requests" / label / (tag + ".json")
    assert digest(before) == site["requests"][tag]
    wire = read(before)
    body = json.loads(wire["messages"][-1]["content"])
    raw = read(d / "response.json")
    assert (
        raw["id"] == note["usage"]["provider_response_id"]
        and wire["chat_template_kwargs"]["enable_thinking"]
    )
    msg = raw["choices"][0]["message"]
    r = dict(
        replica=note["replica"],
        action=note["action"],
        valid=note["valid"],
        stop=note["stop"],
        reasoning_only=bool(
            (msg.get("reasoning") or msg.get("reasoning_content"))
            and not (msg.get("content") or msg.get("tool_calls"))
        ),
        **{
            k: note["usage"][k]
            for k in ("input_tokens", "output_tokens", "total_tokens", "reasoning_tokens")
        },
    )
    if not note["valid"]:
        return r
    args = json.loads(msg["tool_calls"][0]["function"]["arguments"])
    if site["member"] == "osa":
        r.update(args)
        key = args["choice"]
        if key in body["choices"]:
            opt = body["choices"][key]
            r.update(
                operations=[o["operation"] for o in opt["operations"]],
                producer=opt.get("producer"),
                consumer=opt.get("consumer"),
            )
        return r
    r.update(
        {
            k: args[k]
            for k in ("path", "start_line", "selection", "task_id", "recipient", "patch_id")
            if k in args
        }
    )
    if note["action"] == "read_file":
        r["max_lines"] = args.get("max_lines")
        hint = site.get("edit_hint")
        if hint and "start_line" in args and "max_lines" in args:
            r["requested_window_covers_hint"] = (
                args["start_line"] <= hint["line"] < args["start_line"] + args["max_lines"]
            )
    if note["action"] == "complete_work":
        r["passing_receipts_in_view"] = body["decision_context"]["optional_closure"].get(
            "own_passing_checks", []
        )
    if note["action"] == "record_public_check":
        ctx = body["decision_context"]
        ref = args.get("test_sequence")
        r.update(
            check_path=args.get("check_path"), sequence=ref, requirement=args.get("requirement_id")
        )
        entry = next(
            (
                x
                for x in ctx["verification_review"]["registration"]["own"]
                if x["test_sequence"] == ref
            ),
            None,
        )
        r["matches_receipt_file"] = bool(entry and r["check_path"] in entry["paths"])
        if entry:
            ep = GEN / label.split("-")[1] / site["task"] / "episode"
            events = [
                x
                for x in read(ep / "boundary.json")["outcomes"]
                if x.get("worker_id") == site["member"]
            ]
            test = next(
                (
                    t
                    for x in events
                    if (t := ((x.get("response") or {}).get("result") or {}).get("versioned_test"))
                    and t["test_sequence"] == ref
                ),
                None,
            )
            if test:
                flow = [
                    json.loads(line)
                    for line in (ep / "actor/case-stream.jsonl").read_text().splitlines()
                ]
                nodes = {
                    x["node"]
                    for x in flow
                    if x["member"] == site["member"]
                    and x["tree"] == test["tree_hash"]
                    and x["selection"] == test["selection"]
                }
                cited = set(re.findall(r"[\w./-]+\.py::[\w:]+", args["public_input"]))
                r["cited_public_nodes"] = sorted(cited)
                r["absent_from_run"] = sorted(cited - nodes)
    if note["action"] == "replace_file":
        ref = body["decision_context"]["workspace"]["version"]
        folder = (
            GEN
            / label.split("-")[1]
            / site["task"]
            / "episode/prepared/world/control/versions"
            / ref["object_id"]
            / ref["version_id"]
        )
        text = read(next(folder.glob("*.json")))["files"].get(args["path"])
        old = args["old"]
        r.update(
            matches=text.count(old) if text and old else 0,
            literal_backslash_n="\\n" in old,
            changes_text=old != args["new"],
        )
    return r


def main():
    plan = read(ART / "plan.json")
    rows = []
    for site in plan["metadata"]:
        row = dict(
            label=site["label"],
            member=site["member"],
            **{tag: inspect(site, tag) for tag in ("old", "new")},
        )
        rows.append(row)
        print(
            row["label"],
            *[
                str(r.get("error") or r.get("choice") or r.get("action") or r.get("stop"))
                for r in (row["old"], row["new"])
            ],
        )
    if not (WORK / "responses/summary.json").exists():
        return
    totals = {}
    for tag in ("old", "new"):
        v = [x[tag] for x in rows if not x[tag].get("error")]
        totals[tag] = dict(
            responses=len(v),
            errors=len(rows) - len(v),
            valid=sum(x["valid"] for x in v),
            **{
                k: sum(x[k] or 0 for x in v)
                for k in ("input_tokens", "output_tokens", "total_tokens", "reasoning_tokens")
            },
            selected=Counter(x["action"] for x in v if x["valid"]),
        )
    data = dict(
        scope="One request per condition and decision. No tool execution, tests, branch resampling or grading.",
        rows=rows,
        totals=totals,
    )
    (ART / "decisions.json").write_text(json.dumps(data, indent=2) + "\n")
    print(totals)


if __name__ == "__main__":
    main()
