"""Replay the actual v383 scope choices, without pretending the archived model saw a corrected menu."""

from pathlib import Path
import sys, json
from collections import Counter

HERE = Path(__file__).resolve()
CODE = HERE.parents[2]
sys.path[:0] = [str(HERE.parent), str(CODE / "src"), str(Path.cwd() / "tools")]
from proworksim_coding.public_scopes import clean, excerpts
from proworksim_coding import pool
from proworksim_coding.temporal import Timeline
from pro_v374 import TASKS
from panel_v383 import ART as OLD, CACHE, read, fixed
from pydantic import ValidationError

ART = OLD.parent / "local-v384"


def menu(refs):
    t = Timeline(
        dict(
            instance_id="menu",
            panel3562="A3",
            base_tree="base",
            contract_v354=True,
            flow=True,
            reliable=True,
            trial356=True,
            adaptive=True,
            requirements=refs,
            pool="D",
            issue="Replay.",
        )
    )
    pool.opening(t)
    tools = pool.registry(t, 5_000_000)
    wire = pool.wire(tools, {"requirements": refs})
    add = next(x["function"] for x in wire["tools"] if x["function"]["name"] == "ADD_MEMBER")
    choices = add["parameters"]["properties"]["assignments"]["items"]["properties"]["input_case"][
        "enum"
    ]
    assert (
        choices == ["issue", *refs]
        and "input_case=" + "|".join(choices) in wire["messages"][0]["content"]
    )
    assert json.loads(wire["messages"][1]["content"])["requirements"] == refs
    return t, tools["ADD_MEMBER"].schema


def check():
    plan = read(OLD / "plan.json")
    log = {}
    stats = Counter()
    for q in plan["panel"]:
        state = json.loads(read(CACHE / f"requests/{q}1B.json")["messages"][1]["content"])
        original = state["requirements"]
        surviving = clean(original)
        dropped = original.keys() - surviving.keys()
        t, schema = menu(surviving)
        for k in ["issue", *original]:
            spec = dict(job="cause", input_case=k)
            try:
                schema.model_validate(dict(assignments=[spec]))
                valid = True
            except ValidationError:
                valid = False
            try:
                pool.make_spec(t, spec)
                accepted = True
            except ValueError:
                accepted = False
            assert valid == accepted == (k not in dropped)
            stats["rejected_refs" if not valid else "kept_options"] += 1
        fresh = excerpts(state["issue"])
        menu(fresh)
        for name, x in [("old", original), ("filtered", surviving), ("rebuilt", fresh)]:
            stats[name + "_multiple"] += len(set(x.values())) >= 2
            stats[name + "_descriptions"] += sum(
                v.strip().casefold() == "description" for v in x.values()
            )
            stats[name + "_refs"] += len(x)
        log[q] = dict(removed=sorted(dropped), retained=list(surviving), fresh=list(fresh))
    lost = []
    for key, row in read(OLD / "actions.json").items():
        if any(ref in log[row["case"]]["removed"] for job, ref in row["scope_keys"]):
            lost.append(key)
    pro = {}
    for key, v in plan["writer"].items():
        iid = v["iid"]
        if not iid.startswith("instance_"):
            continue
        issue = (TASKS / iid / "instruction.md").read_text()
        fresh = excerpts(issue, pro=True)
        assert clean(fresh) == fresh and all(x in issue for x in fresh.values())
        menu(fresh)
        pro[key] = len(fresh)
    result = dict(summary=dict(stats), verified=log, pro=pro, affected=sorted(lost))
    fixed(ART / "menu.json", result)
    print(stats, Counter(pro.values()), lost)


if __name__ == "__main__":
    check()
