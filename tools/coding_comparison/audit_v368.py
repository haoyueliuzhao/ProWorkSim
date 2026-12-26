"""Offline v368 trajectory audit. Do not infer causality from message counts or edit order."""

from collections import Counter, defaultdict
from pathlib import Path
import json
import csv
import re
import sys

OUT = Path(__file__).resolve().parents[2] / "artifacts/local-v368-audit"


def read(p):
    return json.loads(p.read_bytes())


def text(m):
    value = m.get("content") or ""
    return value if isinstance(value, str) else "".join(x.get("text", "") for x in value)


def checked(e):
    r = e.get("result", e)
    return (
        e["event_type"] in ("artifact_review", "check_result")
        and r.get("tests", 0)
        and r.get("tree", e["project_version"]) == e["project_version"]
        and r["status"] in ("passed", "failed")
        and not r.get("load_failure")
    )


def source_change(e):
    return (
        e["event_type"] == "artifact_checkpoint"
        and e["status"] == "created"
        and e["actor"] == "A"
        and any(
            not p.startswith(("tests/", "test/"))
            and "/tests/" not in p
            and not Path(p).name.startswith("test_")
            and p.endswith(".py")
            for p in e["paths"]
        )
    )


def audit(root):
    annotation = {x["key"]: x for x in csv.DictReader((OUT / "masked-review.csv").open())}
    links = read(root / "linkage.json")
    assert {x["key"] for x in links} == set(annotation) and len(annotation) == len(links) == 162
    index = {(x["arm"], x["task"], x["finding"]): x["key"] for x in links}
    metrics = read(root / "metrics.json")
    agg = defaultdict(Counter)
    detail = []
    transfers = []
    assignments = []
    reviews = []
    for row in metrics["rows"]:
        arm, iid, g = row["arm"], row["instance"], row["group"]
        folder = root / "generation" / arm / iid
        t = read(folder / "timeline.json")
        reg = read(folder / "organization.json")["registry"]
        export = reg["export_tree"]
        terminal = read(folder / "terminal.json")
        usage = row["usage"]
        assert row["balanced"] and row["code"] is not None
        assert usage["total"] == sum(usage.get(k, 0) for k in ("A", "B", "C", "D", "OSA"))
        counts = Counter(
            tokens=usage["total"],
            owner=usage["A"],
            organization=usage.get("OSA", 0),
            peers=usage["total"] - usage["A"] - usage.get("OSA", 0),
            delivered=int(row["delivery"]),
            code=int(row["code"]),
            success=int(row["success"]),
            decline=int(bool(terminal.get("declined"))),
            requests=usage["requests"],
            reused=row["reused"],
            near_cap=int(usage["total"] >= 4500000),
        )
        calls = {}
        touched = []
        actions = []
        senders = set()
        for f in folder.glob("calls/*/*/response.json"):
            body = read(f)
            calls[body["id"]] = f
            if g == "D2" and f.parents[1].name == "A":
                request = read(f.with_name("request.json"))
                if request.get("tools"):
                    state = json.loads(request["messages"][-1]["content"].split("\n", 3)[2])
                    if state["primary_goal"] == "repair":
                        counts["repair"] += 1
                        counts["repair_tokens"] += body["usage"]["total_tokens"]
                        counts["repair_on_base"] += int(
                            state["current_tree"] == t[0]["project_version"]
                        )
                        failures = state["evidence_board"]["open_failures"]
                        counts["repair_older_only"] += int(
                            bool(failures)
                            and all(x["tree"] != state["current_tree"] for x in failures)
                        )
        review_ids = defaultdict(list)
        published = set()
        due_after = set()
        for e in t:
            typ = e["event_type"]
            if typ == "context_presented" and e["actor"] == "A":
                audit = read(calls[e["request"]].with_name("prompt.json"))
                for item in audit["visible_evidence_ids"]:
                    if item.startswith("E"):
                        review_ids[int(item[1:])].append(e["event_id"])
            if typ == "report_published" and e["target"] == "A":
                published.add((e["actor"], e["work_package"]))
            if typ == "context_presented" and e["actor"] in ("B", "C", "D"):
                req = read(calls[e["request"]].with_name("request.json"))
                payload = req["messages"][-1]["content"].split("\n", 3)
                if len(payload) == 4 and payload[0] == "CURRENT ORGANIZATION":
                    state = json.loads(payload[2])
                    work = (e["actor"], e["work_package"])
                    counts["peer_context"] += 1
                    counts["goals"] += int(payload[3].count("Current objective:") == 1)
                    if state.get("report_due"):
                        counts["due"] += 1
                        counts["due_share_available"] += int(state["capabilities"]["share"])
                        if work in published:
                            counts["due_after_report"] += 1
                            due_after.add(work)
                        if g == "D2":
                            counts["due_while_challenging_or_comparing"] += int(
                                state["primary_goal"] in ("distinguish", "challenge")
                            )
                    if "share" in {x["function"]["name"] for x in req.get("tools", [])}:
                        counts["share_available"] += 1
                        counts["version_available"] += int(
                            any(
                                x["function"]["name"] == "share"
                                and "version" in x["function"]["parameters"]["properties"]
                                for x in req["tools"]
                            )
                        )
            if typ == "organization_result":
                counts["window_" + e["status"]] += 1
            if typ == "partner_decision":
                if e["status"] == "invalid":
                    err = e.get("error", "")
                    error = next(
                        (
                            k
                            for s, k in (
                                ("Already assigned", "overlap"),
                                ("validation error", "schema"),
                                ("Received ", "tool_count"),
                                ("Use RESUME", "resume"),
                            )
                            if s in err
                        ),
                        "other",
                    )
                    counts["error_" + error] += 1
                counts["attempts"] += 1
                counts[e["operation"] if e["status"] == "accepted" else "invalid"] += 1
            if source_change(e):
                touched.append(e["event_id"])
            if typ == "assignment_result":
                keys = [
                    x
                    for x in t
                    if x.get("work_package") == e["work_package"]
                    and x["actor"] == e["actor"]
                    and x["event_type"] == "action"
                    and x["event_id"] < e["event_id"]
                ]
                steps = len(keys)
                assigned_tokens = sum(x["tokens"] for x in keys)
                has_test = any(checked(t[j - 1]) for j in e["evidence_ids"])
                assignments.append(
                    dict(
                        task=iid,
                        arm=arm,
                        event=e["event_id"],
                        actor=e["actor"],
                        work=e["work_package"],
                        reason=e["reason"],
                        state=e["status"],
                        steps=steps,
                        action_tokens=assigned_tokens,
                        has_test=has_test,
                    )
                )
                counts["assignments"] += 1
                counts["work_" + e["status"]] += 1
                if e["reason"] == "reassigned":
                    counts["reassigned"] += 1
                    if e["status"] == "unreturned":
                        counts["reassigned_no_return"] += 1
                        counts["no_return_with_check"] += int(has_test)
                        counts["no_return_short"] += int(steps <= 3)
                        counts["no_return_tokens"] += assigned_tokens
            if typ == "action" and e["actor"] == "A":
                for rid in e["requests"]:
                    m = read(calls[rid])["choices"][0]["message"]
                    for c in m.get("tool_calls") or []:
                        fn = c["function"]
                        if fn["name"] != "think":
                            actions.append((e["event_id"], fn["name"], str(fn["arguments"])))
            if checked(e):
                r = e.get("result", e)
                ref = r.get("reference") or {}
                counts["counted_checks"] += 1
                if (
                    ref.get("tests")
                    and ref.get("tree") != e["project_version"]
                    and r.get("invocation")
                    and ref.get("invocation") == r["invocation"]
                    and ref["status"] in ("failed", "passed")
                    and not ref.get("load_failure")
                ):
                    counts[ref["status"] + "_to_" + r["status"]] += 1
        for e in t:
            if e["event_type"] != "artifact_review" or "A" not in e["audience"]:
                continue
            n = e["event_id"]
            r = e["result"]
            presentations = [i for i in review_ids[n] if i > n]
            counts["artifact_reviews"] += 1
            counts["reviews_shown"] += int(bool(presentations))
            counts["reviews_counted"] += int(bool(checked(e)))
            matches = []
            for other in t[n:]:
                if not checked(other) or not r.get("invocation"):
                    continue
                result = other.get("result", other)
                if result.get("invocation") == r["invocation"] and (
                    result.get("test_target") or result.get("target")
                ) == r.get("target"):
                    matches.append(
                        dict(
                            event=other["event_id"],
                            tree=other["project_version"],
                            status=result["status"],
                        )
                    )
            reviews.append(
                dict(
                    arm=arm,
                    task=iid,
                    event=n,
                    target=r.get("target"),
                    actor=e["actor"],
                    invocation=r.get("invocation"),
                    tree=e["project_version"],
                    status=r["status"],
                    counted=bool(checked(e)),
                    base=(r.get("reference") or {}).get("status"),
                    shown=presentations,
                    later_same_input=matches,
                    next_owner_source_events=[
                        x for x in touched if presentations and x > presentations[0]
                    ],
                )
            )
        first = touched[0] if touched else None
        first_seen = None
        for e in t:
            if e["event_type"] != "send" or e["target"] != "A" or e["actor"] == "A":
                continue
            fid = e["finding"]
            rr = reg["receipts"][fid]
            seen = rr["seen"]
            sender = e["actor"]
            tag = "draft" if e["mode"] == "checkpoint" else "report"
            counts[tag] += 1
            counts[tag + "_presented"] += int(bool(seen))
            claim = e["claim"]
            wire_len = None
            if seen:
                q = read(calls[t[seen - 1]["request"]].with_name("request.json"))
                for msg in q["messages"]:
                    if msg["role"] != "user":
                        continue
                    for part in text(msg).split("[Finding ")[1:]:
                        if (
                            part.startswith(fid + " from " + sender + ", source tree ")
                            and "Peer claim, check before use. " in part
                        ):
                            body = part.split("Peer claim, check before use. ", 1)[1].split(
                                "\nSent from "
                            )[0]
                            if body.startswith(claim):
                                wire_len = len(body)
            checks = [
                x
                for x in t[: e["event_id"] - 1]
                if x["actor"] == sender and x["work_package"] == e["work_package"] and checked(x)
            ]
            prior = [
                x["event_id"]
                for x in t[: e["event_id"] - 1]
                if x["actor"] == "A"
                and x["event_type"] == "produced"
                and x["project_version"] == e["project_version"]
            ]
            later = [j for j in touched if seen and j > seen]
            references = [
                (j, n)
                for j, n, a in actions
                if seen and j > seen and re.search(r"\b" + fid + r"\b", a)
            ]
            if tag == "report":
                k = index[arm, iid, fid]
                a = annotation[k]
                counts["label_" + a["label"]] += 1
                counts["report_500"] += int(len(claim) == 500)
                counts["report_full_longer"] += int(bool(wire_len and wire_len > 500))
                counts["report_wire_found"] += int(wire_len is not None)
                counts["report_mentions_exact_checked_hash"] += int(
                    bool(wire_len and any(x["project_version"] in body for x in checks))
                )
                counts["report_mentions_exact_hash_and_target"] += int(
                    bool(
                        wire_len
                        and any(
                            x["project_version"] in body
                            and (
                                x.get("test_target")
                                or x.get("result", {}).get("target")
                                or "INVALID_TARGET_REVIEW"
                            )
                            in body
                            for x in checks
                        )
                    )
                )
                counts["with_sender_check"] += int(bool(checks))
                counts["with_declared_receipt"] += int(
                    bool(e["provenance"]["same_version_receipts"])
                )
                counts["with_version"] += int(e["provenance"]["scope"] != "unspecified")
                counts["with_attachment"] += int(e["has_patch"])
                counts["explicit_reference"] += int(bool(references))
                counts["followed_by_python_change"] += int(bool(later))
                if seen:
                    senders.add(sender)
                    first_seen = min(first_seen or seen, seen)
                    counts["before_python_change"] += int(bool(first and seen < first))
            else:
                k = None
            counts[tag + "_applied"] += int(bool(rr["applied"]))
            if rr["applied"]:
                counts["applied_return_to_owner"] += int(bool(prior))
                counts["applied_retained"] += int(bool(rr["files_in_export"]))
                counts["applied_followed_by_delivery_success"] += int(row["success"])
            transfers.append(
                dict(
                    task=iid,
                    arm=arm,
                    finding=fid,
                    kind=tag,
                    key=k,
                    author=sender,
                    work=e["work_package"],
                    sent=e["event_id"],
                    seen=seen,
                    wire_chars=wire_len,
                    snapshot=e["project_version"],
                    checks=[x["event_id"] for x in checks],
                    previous_owner_version_events=prior,
                    owner_references=references,
                    subsequent_python_file_changes=later,
                    applied=rr["applied"],
                    retained_if_applied=rr["files_in_export"] if rr["applied"] else None,
                )
            )
        counts["work_due_after_report"] = len(due_after)
        counts["any_presented_report"] = int(bool(senders))
        counts["first_report_before_edit"] = int(bool(first and first_seen and first_seen < first))
        counts["any_stamp"] = int(bool(first))
        counts["two_reporters"] = int(len(senders) >= 2)
        detail.append(
            dict(
                task=iid,
                arm=arm,
                group=g,
                seed=row["seed"],
                termination=row["terminal"],
                peak=row["peak"],
                first_python_change=first,
                first_report_seen=first_seen,
                export=export,
                counts=counts,
            )
        )
        agg[g].update(counts)
    assert len(detail) == 48 and sum(c["report"] for c in agg.values()) == len(links)
    result = dict(groups=agg, paired=metrics["paired"], rows=detail)
    for name, obj in [
        ("summary", result),
        ("transfers", transfers),
        ("assignments", assignments),
        ("reviews", reviews),
    ]:
        (OUT / (name + ".json")).write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n")
    for k in sorted(set().union(*agg.values())):
        print(k, *[agg[g][k] for g in ("S", "F3", "D0", "D2")])


if __name__ == "__main__":
    audit(Path(sys.argv[1]))
