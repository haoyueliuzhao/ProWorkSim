"""Bounded blind packets for first pre-contact opportunities and all explicit applications."""

from pathlib import Path
import sys, json, csv, re

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from collaboration_v375 import PRIVATE, OUT, PLAN, folder, read, label, fixed, r
from pro_v374 import TASKS


def brief(text, n):
    s = " ".join(re.sub(r"\x1b\[[0-9;?]*[a-zA-Z]", "", str(text)).split())
    return s if len(s) <= n else s[: n * 2 // 3] + " … " + s[-n // 3 :]


def build():
    rows = list(csv.DictReader((OUT / "materials.csv").open()))
    first = {}
    for x in sorted(rows, key=lambda x: int(x["shown"])):
        if x["before_contact"] == "True" and x["duplicate_key"] == "False":
            first.setdefault((x["task"], x["arm"]), x["ref"])
    selected = set(first.values()) | {x["ref"] for x in rows if x["application"]}
    pilot = read(PLAN / "protocol.json")
    byid = {label(i): i for i, _ in pilot["jobs"]}
    assert len(byid) == 24
    PRIVATE.mkdir(exist_ok=True)
    index = {}
    for x in rows:
        ref = x["ref"]
        if ref not in selected:
            continue
        iid = byid[x["task"]]
        d = folder(iid, x["arm"])
        ev = read(d / "timeline.json")
        m = x["author"]
        start, received = int(x["source"]), int(x["shown"])
        src = ev[start - 1]
        issue = (
            (TASKS / iid / "instruction.md").read_text()
            if iid in pilot["pro"]
            else r.base.public_task(PLAN / "panel.json", iid)["issue"]
        )
        issue = issue.split("<pr_description>")[-1].split("</pr_description>")[0]
        shots = read(d / "inflight.json")["timeline"]["registry"]["items"]

        def patch(tree, width):
            for item in shots.values():
                if item["tree"] != tree:
                    continue
                f = d / "patches" / (item["digest"] + ".diff")
                if f.is_file():
                    lines = [
                        l
                        for l in f.read_text(errors="replace").splitlines()
                        if l.startswith(("+++", "@@", "+", "-")) and not l.startswith("---")
                    ]
                    return brief(" ".join(lines), width)
            return None

        requests = {}
        outputs = {}
        for actor in ("A", m):
            for f in (d / "calls" / actor).glob("*/response.json"):
                rep = read(f)
                requests[rep["id"]] = rep["choices"][0]["message"].get("tool_calls") or []
                q = read(f.with_name("request.json"))
                for block in reversed(q["messages"]):
                    if block["role"] == "tool" and block.get("name") in (
                        "terminal",
                        "file_editor",
                        "public_test",
                    ):
                        v = block["content"]
                        if isinstance(v, list):
                            v = " ".join(part.get("text", "") for part in v)
                        outputs[block["tool_call_id"]] = brief(v, 150)
                        break
        before = []
        own = []
        after = []
        uses = []
        previous = []

        def action(e):
            for q in e.get("requests", []):
                for f in requests.get(q, []):
                    name = f["function"]["name"]
                    if name not in (
                        "terminal",
                        "file_editor",
                        "public_test",
                        "share",
                        "apply_artifact",
                    ):
                        continue
                    try:
                        a = json.loads(f["function"]["arguments"])
                    except (TypeError, ValueError):
                        continue
                    if not isinstance(a, dict):
                        continue
                    s = " ".join(
                        str(a[k])
                        for k in (
                            "command",
                            "path",
                            "target",
                            "mode",
                            "finding",
                            "old_str",
                            "new_str",
                            "message",
                        )
                        if k in a
                    )
                    yield [e["event_id"], name, brief(s, 135), outputs.get(f.get("id"), "")]

        for e in ev:
            j, k, a = e["event_id"], e["event_type"], e["actor"]
            if k == "action":
                if a == m and j < start:
                    own.extend(action(e))
                if a == "A":
                    if j < received:
                        before.extend(action(e))
                    else:
                        for act in action(e):
                            after.append(act)
                            if (
                                re.search(r"\b" + re.escape(x["finding"]) + r"\b", act[2])
                                or src["project_version"][:10] in act[2]
                            ):
                                uses.append(act)
            if a == "A" and k == "artifact_checkpoint":
                if j < received:
                    previous.append([j, e["status"], patch(e["project_version"], 380)])
                elif (
                    e["status"] in ("created", "applied", "integrated", "reverted")
                    and len(previous) < 40
                ):
                    uses.append(
                        [j, e["status"], e.get("finding"), patch(e["project_version"], 290)]
                    )
            if a == "A" and k == "presented" and j < received:
                earlier = ev[e["source_event"] - 1]
                previous.append(
                    [
                        j,
                        "earlier_peer",
                        brief(earlier.get("claim"), 160),
                        patch(earlier["project_version"], 240)
                        if earlier.get("has_patch")
                        else None,
                    ]
                )
            if k in ("artifact_review", "check_result") and a in ("A", m):
                z = e.get("result", e)
                record = [
                    j,
                    "check",
                    z.get("test_target") or z.get("target"),
                    z.get("status"),
                    z.get("tests"),
                    z.get("failures"),
                    z.get("errors"),
                ]
                if a == "A" and j < received:
                    previous.append(record)
                elif a == "A" and j > received:
                    uses.append(record)
                elif a == m and j < start:
                    own.append(record)
        obj = dict(
            id=ref,
            issue=brief(issue, 780),
            published=start,
            presented=received,
            first_peer_material_seen_by_producer=x["contact"] or None,
            product=brief(src.get("claim"), 620),
            code=patch(src["project_version"], 980) if src.get("has_patch") else None,
            investigation=own[-7:],
            prior_owner=before[-8:],
            prior_artifacts=previous[-4:],
            earlier_action_count=max(0, len(before) - 8),
            next_owner=after[:5],
            linked_or_later=uses[:8],
            applied=x["application"] or None,
            same_final_tree=x["applied_tree_matches_final"] or None,
        )
        fixed(PRIVATE / (ref + ".json"), obj)
        index[ref] = dict(
            first=ref in first.values(),
            applied=bool(x["application"]),
            digest=r.digest(PRIVATE / (ref + ".json")),
        )
    fixed(OUT / "selection.json", index)
    for j in range(3):
        keys = sorted(index)[j::3]
        (PRIVATE / f"part{j + 1}.txt").write_text("\n".join(keys) + "\n")
        print(j + 1, len(keys), sum((PRIVATE / (k + ".json")).stat().st_size for k in keys))


if __name__ == "__main__":
    build()
