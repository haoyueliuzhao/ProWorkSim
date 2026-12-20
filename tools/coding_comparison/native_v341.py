"""Pre-labelled paired temporal decision comparison. Local inference only."""

from pathlib import Path
import json
import sys
import os
import itertools
from copy import deepcopy

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE.parent), str(ROOT / "src")]
from native_v340 import configure, pilot, read, write, digest, Local, summarize
from points_v341 import ART, SAVE, KEYS, NEW, point, old
from proworksim_coding.windows import wire, parse, execute, selection, LABELS
from proworksim_coding.coordination import edges

PLAN = ART / "protocol.json"
ARMS = ("T0", "T1", "T2")
REVIEWS = [ART / f"review-{i}.json" for i in ("one", "two")]


def verify_reviews():
    index = read(ART / "blind-index.json")
    packet = read(SAVE / "blind.json")
    results = {}
    for path in REVIEWS:
        review = read(path)
        assert set(review) == set(index) == set(packet["cases"])
        for blind, k in index.items():
            labels = review[blind]
            choices = {
                **LABELS,
                "accept": [*packet["cases"][blind]["operations"], *packet["extra_operations"]],
            }
            for field, options in choices.items():
                assert (
                    isinstance(labels[field], list)
                    and labels[field]
                    and set(labels[field]) <= set(options)
                ), (path, k, field, labels[field])
            results.setdefault(k, []).append(labels)
    return results


def build():
    jobs = []
    inputs = [
        HERE,
        HERE.with_name("native_v340.py"),
        HERE.with_name("native_v339.py"),
        HERE.with_name("serve_local_v318.py"),
        HERE.with_name("points_v341.py"),
        HERE.with_name("blind_v341.py"),
        HERE.with_name("checkpoint_v340.py"),
        HERE.with_name("queue_local_v326.py"),
        HERE.with_name("submission_parser_v320.py"),
        old.PANEL,
        ART / "blind-index.json",
        SAVE / "blind.json",
        *REVIEWS,
        *(
            ROOT / "src/proworksim_coding" / f
            for f in (
                "timing_policy.py",
                "temporal.py",
                "windows.py",
                "coordination.py",
                "model.py",
            )
        ),
    ]
    checks = {}
    index = {k: b for b, k in read(ART / "blind-index.json").items()}
    choices = read(SAVE / "blind.json")["cases"]
    perms = list(itertools.permutations(ARMS))
    for i, k in enumerate(KEYS):
        t, left = point(k)
        menu = selection(t, left)
        assert menu == choices[index[k]]["operations"]
        for op in menu.values():
            s = deepcopy(t)
            dims = execute(s, op, left)
            assert bool(dims) != bool(op["delta"].get("schedule_only"))
            assert all(a in s.package and b in s.package for a, b in edges(s.plan))
            assert set(s.queue) <= set(s.package)
        if k != "B12":
            for m in t.package:
                state = (SAVE if k in NEW else old.SAVE) / k / (m + ".json")
                entry = read(state)
                assert (
                    entry["state"]["candidate"]["tree"] == t.current[m]
                    and not entry["action_differences"]
                )
                inputs.append(state)
        common = []
        for arm in perms[i % 6]:
            folder = SAVE / k
            folder.mkdir(exist_ok=True, parents=True)
            path = folder / (arm + ".json")
            w = wire(t, left, arm)
            write(path, w)
            body = json.loads(w["messages"][1]["content"])
            body.pop("history")
            w["messages"][1]["content"] = body
            common.append(w)
            jobs.append([k, arm])
            inputs.append(path)
        assert common[0] == common[1] == common[2]
        checks[k] = dict(
            task=t.task["instance_id"],
            events=len(t.events),
            actors=len(t.package),
            left=left,
            options=len(menu),
            restorable=k != "B12",
        )
    return jobs, inputs, checks


def freeze():
    if PLAN.exists():
        raise FileExistsError(PLAN)
    verify_reviews()
    jobs, inputs, checks = build()
    write(
        PLAN,
        dict(
            jobs=jobs,
            checks=checks,
            model=pilot.MODELS["Q"]["repo"],
            revision=pilot.MODELS["Q"]["revision"],
            context=131072,
            output=6144,
            thinking=True,
            dtype="bfloat16",
            seed=318,
            attempts=1,
            paid_api=False,
            experience=False,
            cn=False,
            primary="action accepted by both independent Codex reviewers, denominator 12 including invalid and disputed. Also report union and field agreement. No human gold.",
            secondary="actions accepted by either, agreement on stage/handoff/validity/window, structural vs schedule, usage, original eight vs four additional points.",
            exploration="First restorable T2 structural or D7 choice accepted by both addressing a live exchange, with equal tools and remaining budget. Prioritize an already presented current attachment requiring return over a new channel. In a tie prefer the later checkpoint of the same task, then lower numeric B ID. No forced change. No v342 entry on format alone.",
            files={str(p.relative_to(ROOT)): digest(p) for p in inputs},
        ),
    )


def run(k, a, slot, plan):
    folder = pilot.WORK / "generation" / a / k
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    request = read(SAVE / k / (a + ".json"))
    model = Local(
        pilot.WORK / f"runtime-Q-{slot}/inference.sock",
        folder,
        plan["checks"][k]["left"],
        plan["model"],
        plan["seed"],
    )
    result = model("OSA", request)
    try:
        decision = parse(result, request)
    except (KeyError, IndexError, TypeError, ValueError, AttributeError) as err:
        decision = dict(action="invalid", error=str(err)[:120])
    key = decision.get("operation")
    body = json.loads(request["messages"][1]["content"])
    order = body["operations"].get(key, {}).get("order", [])
    write(
        folder / "decision.json",
        dict(
            key=k,
            condition=a,
            decision=decision,
            order=order,
            response_id=result["id"],
            usage={
                p: result["usage"][p]
                for p in ("prompt_tokens", "completion_tokens", "total_tokens")
            },
            finish=result["choices"][0]["finish_reason"],
        ),
    )


if __name__ == "__main__":
    os.umask(0o077)
    if not os.getuid():
        raise RuntimeError("ordinary user only")
    configure("v341", HERE)
    op, *args = sys.argv[1:]
    if op == "freeze":
        freeze()
        sys.exit()
    plan = read(PLAN)
    for path, h in plan["files"].items():
        if digest(ROOT / path) != h:
            raise ValueError(path)
    if op == "launch":
        pilot.launch()
    elif op == "queue":
        pilot.queue(plan, decision_summary=summarize)
    elif op == "serve":
        import serve_local_v318

        serve_local_v318.main("Q", args[0], "v341", args[1], "shared", kv_bytes=13 * 1024**3)
    elif op == "generate" and args[:2] in plan["jobs"]:
        run(*args, plan)
    else:
        raise ValueError(op)
