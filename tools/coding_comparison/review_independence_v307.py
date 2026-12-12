"""Offline chronology for v307. Match each recipient's actual tool response to the trace."""

from collections import Counter
import json
import re
from audit_v307 import DEST, ROOT, read

EDIT = {"replace_file", "write_file", "create_file", "delete_file", "rename_file"}
TEST = {"run_tests", "run_patch_review_tests"}
SCAN = {"read_file", "search_file", "search_repository", "list_files"}


def report(row):
    path = ROOT / row["source"]
    ep = path / "episode"
    actions = row["work"]["actions"]
    responses = {}
    step_for = {}
    n = 0
    with (ep / "runtime/experience.jsonl").open() as stream:
        for line in stream:
            e = json.loads(line)
            p = e["payload"]
            if e["kind"] == "model_response":
                responses[p["call_id"]] = p["service_completion_id"]
            elif e["kind"] == "model_tool_result":
                n += 1
                step_for.setdefault(responses[p["call_id"]], n)
                assert e["sequence"] == actions[n - 1]["event"]
    assert n == len(actions)

    def visible(e):
        if not e.get("first_visible"):
            return None
        f = ROOT / e["first_visible"]
        target = read(f)["payload"]["member_id"]
        assert target == e["recipient"]
        return step_for.get(read(f.parent / "http_response.raw")["id"])

    sent = [
        dict(
            step=e["step"],
            sender=e["member"],
            recipient=e["recipient"],
            first_matched_response_step=visible(e),
        )
        for e in actions
        if e["tool"] == "send_message" and e["ok"]
    ]
    first_contact = min((x["step"] for x in sent), default=n + 1)
    own = {}
    files = {}
    for who in ("member_001", "member_002"):
        done = [e for e in actions if e["member"] == who and e["ok"]]
        probes = [e for e in done if e["tool"] in SCAN]
        reads = {e["path"] for e in probes if e["tool"] == "read_file" and e.get("path")}
        files[who] = reads
        own[who] = dict(
            first_lookup=next((e["step"] for e in probes), None),
            before_first_message=[e["step"] for e in probes if e["step"] < first_contact],
            first_edit=next((e["step"] for e in done if e["tool"] in EDIT), None),
            first_product_edit=next(
                (
                    e["step"]
                    for e in done
                    if e["tool"] in EDIT
                    and e.get("path")
                    and not re.search(r"(^|/)(testing|tests?|test_[^/]+)(/|$)", e["path"])
                ),
                None,
            ),
            read_files=sorted(reads),
            first_test=next(
                (e["step"] for e in done if e["tool"] in TEST and e.get("executed")), None
            ),
        )
    peer_view = min(
        (
            x["first_matched_response_step"]
            for x in sent
            if x["sender"] == "member_002" and x["first_matched_response_step"]
        ),
        default=None,
    )
    first_edit = own["member_001"]["first_product_edit"]
    endpoint = read(path / "endpoints.json")["code"]
    score = next((ROOT / endpoint["receipt"]).parent.rglob("report.json"))
    res = read(score)[row["task"]]
    assert res["resolved"] == row["code"]
    failures = [
        line.strip()
        for line in re.sub(
            r"\x1b\[[0-9;]*m", "", (score.parent / "test_output.txt").read_text(errors="replace")
        ).splitlines()
        if line.startswith(("E ", "> "))
    ]
    tests = [
        dict(
            step=e["step"],
            member=e["member"],
            source=e["source"],
            selection=e["selection"],
            counts=e["counts"],
            passed=e["passed"],
        )
        for e in actions
        if e["tool"] in TEST and e.get("executed")
    ]
    return dict(
        task=row["task"],
        arm=row["arm"],
        members=own,
        common_read_files=sorted(files["member_001"] & files["member_002"]),
        messages=sent,
        peer_visible_by_first_product_edit=(
            peer_view <= first_edit if first_edit and peer_view else None
        ),
        tests=tests,
        integrated_by_signer=row["work"]["integrated_by_signer"],
        cross_query_pairs=row["work"]["cross_actor_same_query_only"],
        rejection_counts=Counter(e["tool"] for e in actions if e["ok"] is False),
        code=row["code"],
        delivery=row["delivery"],
        termination=row["termination"],
        tokens=row["new_tokens"],
        final_source=endpoint["source_reference"],
        same_source_signer_tests=[
            x["step"]
            for x in tests
            if x["source"] == endpoint["source_reference"] and x["member"] == "member_001"
        ],
        official={
            k: dict(passed=len(v["success"]), failed=v["failure"])
            for k, v in res["tests_status"].items()
            if k in ("FAIL_TO_PASS", "PASS_TO_PASS")
        },
        official_error_lines=failures[-12:] if not row["code"] else [],
        report=str(score.relative_to(ROOT)),
    )


if __name__ == "__main__":
    rows = [report(r) for r in read(DEST / "results.json")["rows"]]
    (DEST / "chronology.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n")
    for x in rows:
        print(
            x["task"][-5:],
            x["arm"],
            x["members"]["member_001"]["first_product_edit"],
            [
                m["first_matched_response_step"]
                for m in x["messages"]
                if m["sender"] == "member_002"
            ],
            x["same_source_signer_tests"],
            x["peer_visible_by_first_product_edit"],
        )
