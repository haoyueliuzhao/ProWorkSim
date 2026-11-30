"""Offline joins only. A repeated public selector is a coverage proxy, not proof of redundant work."""

from collections import Counter, defaultdict
import json
from pathlib import Path
from report_osa_coverage_pair import ART, OUT, ROOT


def key(ref, filehash):
    if not isinstance(ref, dict) or not all(
        (ref.get("object_id"), ref.get("version_id"), filehash)
    ):
        return None
    return ref["object_id"], ref["version_id"], filehash


def analyze(episode, prefix):
    result = json.loads((episode / "result.json").read_bytes())
    events = json.loads((episode / "boundary.json").read_bytes())["outcomes"]
    # Continuations contain only post-fork outcomes; add the actual prefix to get team opportunity ordinals.
    if result["prefix_tokens"] != prefix["prefix_tokens"]:
        raise ValueError("Prefix token binding differs")
    products = {}
    tested = defaultdict(list)
    receipts = []
    edits = []
    messages = []
    rejects = Counter()
    for step, o in enumerate(events, prefix["fork_step"] + 1):
        d = o.get("decision") or {}
        response = o.get("response") or {}
        op = d.get("action")
        if not response.get("ok"):
            if op == "record_public_check":
                rejects[(response.get("error") or {}).get("message", "unspecified")] += 1
            continue
        r = response.get("result") or {}
        ident = key(r.get("source_reference"), r.get("files_sha256"))
        actor = o["worker_id"]
        if (
            op in {"replace_file", "write_file", "delete_file", "rename_file", "create_file"}
            and ident
        ):
            edits.append(
                dict(step=step, actor=actor, path=d.get("arguments", {}).get("path"), version=ident)
            )
        if op == "send_message" and r.get("message_sequence"):
            messages.append(
                dict(
                    step=step, sequence=r["message_sequence"], recipient=r["recipient"], actor=actor
                )
            )
        if op == "fix_patch" and ident:
            products[r["patch_id"]] = ident
        if (
            op not in {"run_tests", "run_patch_review_tests"}
            or not ident
            or r.get("executed") is not True
            or r.get("command_executed") is False
        ):
            continue
        selection = (r.get("selection_normalization") or {}).get("executed")
        event = r.get("report_event") or {}
        if (
            not selection
            or not r.get("report_id")
            or not response.get("command_id")
            or event.get("operation_id") != response["command_id"]
        ):
            continue
        k = (*ident, json.dumps(selection, sort_keys=True))
        rid = r["report_id"]
        prior = tested[k]
        entry = dict(
            step=step,
            tool=op,
            tester=actor,
            version=ident,
            published_patch_ids=[p for p, v in products.items() if v == ident],
            report=rid,
            passed=r.get("passed"),
            selection=selection,
            prior_same_version_target=[a["report"] for a in prior],
            same_target_other_actor=any(a["tester"] != actor for a in prior),
        )
        if op == "run_patch_review_tests":
            patch = r.get("review_patch_id")
            entry["review_on_bound_patch"] = bool(
                patch and products.get(patch) == ident and patch == d["arguments"].get("patch_id")
            )
        receipts.append(entry)
        prior.append(entry)
    return dict(
        tests=receipts,
        postfork_edits=edits,
        addressed_messages=messages,
        rejected_requirement_checks=dict(rejects),
        independent_test_design="manual review required: new target is neither necessary nor sufficient for discriminating evidence",
    )


def main():
    rows = {}
    for path in sorted(ART.glob("*-paired-result.json")):
        pair = json.loads(path.read_bytes())
        iid = pair["task"]
        checkpoint = OUT / "checkpoints" / iid
        snap = (
            json.loads((checkpoint / "manifest.json").read_bytes())
            if (checkpoint / "manifest.json").is_file()
            else json.loads((checkpoint / "checkpoint/manifest.json").read_bytes())
        )
        if snap["identity"] != pair["identity"]:
            raise ValueError("Wrong fork")
        step = json.loads((checkpoint / "eligibility.json").read_bytes())["coverage"]["activity"][
            "step"
        ]
        rows[iid] = {
            a: analyze(
                OUT / a / iid / "episode", dict(prefix_tokens=snap["prefix_tokens"], fork_step=step)
            )
            for a in ("coverage", "current")
        }
    (ART / "paired-verification-overlap.json").write_text(json.dumps(rows, indent=2) + "\n")
    for iid, z in rows.items():
        for a, v in z.items():
            print(
                iid,
                a,
                len(v["tests"]),
                sum(t["same_target_other_actor"] for t in v["tests"]),
                v["rejected_requirement_checks"],
            )


if __name__ == "__main__":
    main()
