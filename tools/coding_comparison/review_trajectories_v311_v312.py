"""Offline review only. Join archived actions, real OSA inputs and official reports."""

from pathlib import Path
from collections import Counter
from functools import lru_cache
from jsonschema import Draft202012Validator
import csv
import hashlib
import json

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "artifacts/osa-trajectory-review-v311-v312"


def read(path):
    return json.loads(path.read_bytes())


def write(name, rows):
    with (OUT / name).open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def snap(ep, ref):
    (path,) = (ep / "prepared/world/control/versions" / ref["object_id"] / ref["version_id"]).glob(
        "*.json"
    )
    return content(path)


@lru_cache(maxsize=128)
def content(path):
    doc = read(path)
    assert set(doc) == {"files", "entry_metadata", "included_patch_ids"}
    return hashlib.sha256(
        json.dumps(
            [doc["files"], doc["entry_metadata"]], sort_keys=True, ensure_ascii=False
        ).encode()
    ).digest()


def inspect_call(f, wire, task):
    payload = json.loads(wire["messages"][-1]["content"])
    msg = read(f.parent / "http_response.raw")["choices"][0]["message"]
    tools = msg.get("tool_calls") or []
    schema = wire["tools"][0]["function"]["parameters"]
    choice = ""
    errors = []
    if len(tools) != 1:
        errors.append("tool_count")
    else:
        try:
            args = json.loads(tools[0]["function"]["arguments"])
            errors.extend(e.validator for e in Draft202012Validator(schema).iter_errors(args))
            choice = args.get("choice", "") if isinstance(args, dict) else ""
        except json.JSONDecodeError:
            errors.append("malformed_json")
    return dict(
        task=task,
        step=payload["project"]["trigger"]["step"],
        phase="repair" if "repair" in payload else "first",
        error=" ".join(sorted(set(errors))),
        choice=choice,
        request=f.parent.name,
    )


def review(v, r, calls):
    ep = ROOT / r["source"] / "episode"
    source = r["official_sources"]["code"]
    folder = (ROOT / source["receipt"]).parent
    (path,) = folder.rglob("report.json")
    raw = read(path)[r["task"]]
    assert raw["resolved"] == r["code"] and not raw.get("infra_failure")
    assert hashlib.sha256((ep.parent / "locked.patch").read_bytes()).hexdigest() == source["patch"]
    target, reg = [raw["tests_status"][k] for k in ("FAIL_TO_PASS", "PASS_TO_PASS")]
    assert r["status"] == "closed" and r["delivery"] is not None
    if r["active_submit"]:
        assert r["official_sources"]["delivery"]["patch"] == source["patch"]
    tests = [e for e in r["timeline"] if "passed" in e]
    final = [e for e in tests if e["source"] == source["source_reference"]]

    def edits(n):
        return {e["path"] for e in r["timeline"] if e.get("path") and e["who"] == "member_00" + n}

    summaries = [json.loads(l)["summary"] for l in (ep / "verification.jsonl").open()]
    links = {
        (x["receipt"], x["requirement"], x["input"], x["expected"]): x
        for a in summaries
        for x in a["links"]
    }

    def recognized(x):
        return any(z["status"] != "UNVERIFIED" for z in x["requirements"].values())

    actual = []
    for f in (ep / "osa-api").glob("*/request.json"):
        wire = read(f)["payload"]["wire"]
        project = json.loads(wire["messages"][-1]["content"])["project"]
        actual.append(project["public_coverage"])
        calls.append(inspect_call(f, wire, r["task"]))
    assert len(actual) == r["by_part"].get("OSA", {}).get("calls", 0)
    checks = []
    for x in r["changes"]:
        for q in x.get("verification", []):
            obj = q["target"]
            key = snap(ep, obj)
            related = [t for t in tests if t["at"] > x["step"] and t["who"] == q["reviewer"]]
            same = [t["at"] for t in related if t["source"] != obj and snap(ep, t["source"]) == key]
            checks.append(
                dict(
                    task=r["task"],
                    step=x["step"],
                    reviewer=q["reviewer"],
                    target=obj["object_id"] + "/" + obj["version_id"],
                    final_target=q["same_as_locked"],
                    exact=" ".join(map(str, q["exact_steps"])),
                    same_snapshot=" ".join(map(str, same)),
                    matching=bool(same or q["exact_steps"]),
                )
            )
    opening = read(ROOT / f"artifacts/osa-team-v{v}/openings" / (r["task"] + ".json"))
    mode = (
        (opening["selection"] or {}).get("duty", "fallback") if r["arm"] in ("I", "D") else r["arm"]
    )
    stop = {}
    if not r["active_submit"]:
        # Use the persisted dispatch time, never the order of directory entries.
        last = max((ep / "api").glob("*/request.json"), key=lambda f: read(f)["time"])
        req = read(last)["payload"]
        wire = req["wire"]
        response = read(last.parent / "http_response.raw")["choices"][0]["message"]
        stop = dict(
            task=r["task"],
            arm=r["arm"],
            signer=req["member_id"],
            code=r["code"],
            offered=any(t["function"]["name"] == "submit_integration" for t in wire["tools"]),
            closing_view=any(
                "Submit the current tree with" in str(m.get("content"))
                for m in wire["messages"][-4:]
            ),
            attempts=len(
                read(ep.parent / "generation-status.json")["submission_attempts"]["attempts"]
            ),
            action=" ".join(o["function"]["name"] for o in response.get("tool_calls") or []),
            shown_tokens=json.loads(wire["messages"][-1]["content"].split("\n", 1)[1])[
                "organization"
            ]["remaining_tokens"],
        )
    return (
        dict(
            stage=v,
            task=r["task"],
            arm=r["arm"],
            mode=mode,
            code=r["code"],
            delivery=r["delivery"],
            submitted=r["active_submit"],
            tokens=r["logical_with_opening"],
            yuan=(r["nanoyuan"] + (opening["nanoyuan"] if r["arm"] in ("I", "D") else 0)) / 1e9,
            calls=r["calls"],
            osa_calls=len(actual),
            cache_hit=r["provider"]["cached"],
            input=r["provider"]["input"],
            overlap=" ".join(sorted(edits("1") & edits("2"))),
            peer_edits=len(edits("2")),
            signer_edits=len(edits("1")),
            sent=r["sent"],
            presented=r["matched"],
            peer_patch=bool(r["products"]["adopted"]),
            repeated=r["same_actor_source_selection_repeats"],
            tests=len(tests),
            final_tests=" ".join(str(x["at"]) + ("+" if x["passed"] else "-") for x in final),
            ever_green=any(x["passed"] for x in final),
            last_green=bool(final and final[-1]["passed"]),
            final_ref=source["source_reference"]["version_id"],
            snapshots=len(summaries),
            supported_snapshots=sum(map(recognized, summaries)),
            claims=len(links),
            matching_claims=sum(bool(x["matched"]) for x in links.values()),
            verified=sum(x["verified"] for x in links.values()),
            supported_osa_requests=sum(map(recognized, actual)),
            changes=sum(x["L0"] for x in r["changes"]),
            work=sum(x["L1"] for x in r["changes"]),
            target_pass=len(target["success"]),
            target_fail=len(target["failure"]),
            regression_fail=len(reg["failure"]),
            failed_targets=" | ".join(target["failure"]),
            failed_regressions=" | ".join(reg["failure"]),
            locked_patch=source["patch"],
            trace=r["source"],
        ),
        checks,
        stop,
    )


def main():
    rows, checks, missing, calls = [], [], [], []
    OUT.mkdir(exist_ok=True)
    for v in (311, 312):
        a = read(ROOT / f"artifacts/osa-team-v{v}/audit.json")
        for r in a["rows"]:
            record, check, stop = review(v, r, calls)
            rows.append(record)
            checks.extend(check)
            if stop:
                missing.append(stop)
        for arm in a["groups"]:
            g = [r for r in rows if r["stage"] == v and r["arm"] == arm]
            print(
                v,
                arm,
                {
                    k: sum(x[k] for x in g)
                    for k in (
                        "calls",
                        "osa_calls",
                        "sent",
                        "presented",
                        "peer_patch",
                        "repeated",
                        "tests",
                        "ever_green",
                        "last_green",
                        "snapshots",
                        "claims",
                        "matching_claims",
                        "verified",
                        "supported_osa_requests",
                        "supported_snapshots",
                    )
                },
                "overlap",
                sum(bool(x["overlap"]) for x in g),
                "cache",
                round(sum(x["cache_hit"] for x in g) / sum(x["input"] for x in g), 3),
                "false_green",
                sum(x["ever_green"] and not x["code"] for x in g),
            )
    print(
        "failures",
        Counter(
            (bool(r["target_fail"]), bool(r["regression_fail"])) for r in rows if not r["code"]
        ),
    )
    write("runs.csv", rows)
    write("verification.csv", checks)
    print(Counter((x["phase"], x["error"]) for x in calls))
    write("decision-calls.csv", sorted(calls, key=lambda x: (x["task"], x["step"], x["phase"])))
    write("without-submission.csv", missing)


if __name__ == "__main__":
    main()
