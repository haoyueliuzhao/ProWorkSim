"""Rebuild each invalid public target's original Git tree and recheck discovery only."""

# ruff: noqa: E402
from collections import defaultdict, Counter
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from types import SimpleNamespace
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_v35612 import ART, task
from audit_v35611 import RUN, ROOT, load
from proworksim_coding.actor import CACHE, DOCKER
from proworksim_coding.owner_feedback import work_gap
from proworksim_coding.evidence import recent_verification

BODY = """
import json,sys
data=json.load(sys.stdin)
rows=[]
for snapshot in data['trees']:
    tree=snapshot['tree']
    subprocess.run(['git','read-tree',data['base']],check=True)
    if snapshot['diff']:
        subprocess.run(['git','apply','--cached','--whitespace=nowarn','-'],input=snapshot['diff'].encode(),check=True)
    assert subprocess.check_output(['git','write-tree']).decode().strip()==tree
    names=test_index(data['base'],tree,data['entry'],'')[0]
    for row in snapshot['cases']:
        assert row['target'] not in names
        rec,feedback=check_public(data['entry'],data['base'],tree,'compare',row['target'],names)
        assert rec['invalid'] and not feedback['executed']
        options=feedback['available']
        assert all(item['target'] in names for item in options)
        rows.append(dict(row,tree=tree,top=options[0] if options else None))
print(json.dumps(rows))
"""


def replay(item):
    iid, trees = item
    t = task(iid, "S")
    payload = dict(base=t["base_tree"], entry=t["public_tests"], trees=list(trees.values()))
    lib = CACHE / "py312"
    cmd = [
        *DOCKER,
        "run",
        "--rm",
        "-i",
        "--init",
        "--pull=never",
        "--network=none",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--pids-limit=32",
        "--cpus=1",
        "--memory=1g",
        "--memory-swap=1g",
        "-w",
        "/testbed",
        "--mount",
        f"type=bind,src={lib},dst={lib},readonly",
        "--entrypoint",
        str(lib / "bin/python"),
        t["actor_image"],
        "-I",
        "-c",
        (ROOT / "src/proworksim_coding/public_checks.py").read_text() + BODY,
    ]
    result = subprocess.run(
        cmd, input=json.dumps(payload).encode(), stdout=subprocess.PIPE, check=True, timeout=100
    )
    return json.loads(result.stdout)


def collect():
    cases = defaultdict(dict)
    windows = []
    repeated = []
    counts = Counter()
    for d in sorted((RUN / "generation").glob("*/*")):
        t = load(d / "timeline.json")
        role = d.parent.name
        iid = d.name
        base = task(iid, "S")["base_tree"]
        patches = {
            e["project_version"]: d / "patches" / (e["digest"] + ".diff")
            for e in t
            if e["event_type"] == "private_snapshot"
        }
        osa = {
            load(p)["id"]: p.with_name("request.json") for p in d.glob("calls/OSA/*/response.json")
        }
        for idx, e in enumerate(t):
            if e["event_type"] == "partner_decision":
                old = json.loads(load(osa[e["request"]])["messages"][1]["content"])
                state = SimpleNamespace(
                    current={"A": old["owner_tree"]},
                    task=dict(base_tree=base),
                    registry=dict(current_files={}),
                    events=t[:idx],
                    messages={},
                )
                gap = work_gap(state)
                windows.append(
                    dict(
                        task=iid,
                        event=e["event_id"],
                        obstacles=gap["current_obstacles"],
                        counted=gap["last_counted_by_member"],
                    )
                )
            if e["event_type"] == "public_test_arguments":
                counts[e["status"]] += 1
                if e.get("mode") == "find":
                    counts["find"] += 1
            review = e["event_type"] == "artifact_review"
            if not (
                review
                or (
                    e["event_type"] == "check_result"
                    and e.get("method") in ("selection", "compare", "run")
                )
            ):
                continue
            counts[e["status"]] += 1
            if e["status"] == "no_cases":
                state = SimpleNamespace(
                    events=t[: idx + 1], current={e["actor"]: e["project_version"]}
                )
                repeated.append(
                    dict(
                        task=iid,
                        event=e["event_id"],
                        repeats=recent_verification(state, e["actor"]).get(
                            "consecutive_same_outcomes", 1
                        ),
                    )
                )
            if e["status"] != "invalid_target":
                continue
            if review:
                target = e["result"]["target"]
            else:
                (target,) = [
                    a["target"]
                    for a in t
                    if a["event_type"] == "public_test_arguments"
                    and a["source_event"] == e["source_event"]
                    and a.get("mode") != "find"
                    and a["status"] == "valid"
                ]
            tree = e.get("result", {}).get("tree") or e["project_version"]
            diff = "" if tree == base else patches[tree].read_text()
            record = cases[iid].setdefault(tree, dict(tree=tree, diff=diff, cases=[]))
            record["cases"].append(dict(task=iid, arm=role, event=e["event_id"], target=target))
    assert counts["invalid_target"] == 22 and counts["valid"] == 67
    return cases, windows, repeated, counts


if __name__ == "__main__":
    cases, windows, repeated, counts = collect()
    with ThreadPoolExecutor(2) as pool:
        rows = [row for group in pool.map(replay, cases.items()) for row in group]
    labels = Counter(r["top"]["via"] if r["top"] else "no_match" for r in rows)
    data = dict(
        historical=counts,
        replayed=len(rows),
        separate_trees=sum(map(len, cases.values())),
        suggestions=labels,
        rows=rows,
        zero_cases=repeated,
        decision_windows=windows,
        model_calls=0,
        scope="Discovery on exact public trees, no automatic replacement or execution. Decision windows replay receipt fields only, not model choices.",
    )
    (ART / "replay.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    print(labels, counts, len(windows), repeated)
