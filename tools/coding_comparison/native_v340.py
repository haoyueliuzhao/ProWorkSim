"""Eight paired local decisions. Never call a worker or a scorer from this queue."""

from pathlib import Path
import os
import sys
import json

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE.parent), str(ROOT / "src")]
import native_v339 as pilot
from checkpoint_v340 import ART, SAVE, POINTS, load_point, PANEL
from proworksim_coding.timing_policy import decision_wire, parse, apply, alternatives
from proworksim_coding.model import Local
from native_v339 import digest, write, read


def configure(profile, entry):
    pilot.HERE = entry
    pilot.PROFILE = profile
    pilot.UNIT = "proworksim-native-" + profile
    pilot.LABEL = "local-" + profile
    pilot.WORK = pilot.host.WORK = pilot.CACHE / pilot.LABEL
    pilot.resources.FRACTIONS[profile] = 0.44
    return pilot.WORK


PLAN = ART / "protocol.json"


def freeze():
    if PLAN.exists():
        raise FileExistsError(PLAN)
    controls = read(ART / "controls.json")
    if len(controls["controls"]) != 8 or set(controls["points"]) != set(POINTS):
        raise ValueError("A admission")
    paths = [
        HERE,
        HERE.with_name("checkpoint_v340.py"),
        HERE.with_name("check_v340.py"),
        Path(pilot.__file__),
        HERE.with_name("serve_local_v318.py"),
        PANEL,
        ART / "controls.json",
        *sorted((ROOT / "src/proworksim_coding").glob("*.py")),
    ]
    jobs = []
    for idx, k in enumerate(POINTS):
        t, left = load_point(k)
        for m in t.package:
            paths.append(SAVE / k / (m + ".json"))
        for arm in ["T0", "T1"] if idx % 2 == 0 else ["T1", "T0"]:
            jobs.append([k, arm])
            path = SAVE / k / (arm + ".json")
            write(path, decision_wire(t, left, arm))
            paths.append(path)
    write(
        PLAN,
        dict(
            points=POINTS,
            jobs=jobs,
            revision=pilot.MODELS["Q"]["revision"],
            model=pilot.MODELS["Q"]["repo"],
            thinking=True,
            seed=318,
            context=131072,
            output=6144,
            attempts=1,
            team_budget=5000000,
            training=False,
            experience=False,
            cn=False,
            stage_C="review after B. Require 4 distinct eligible mismatches with usable T1 change, no resampling. D7 only is not structural.",
            files={str(p.relative_to(ROOT)): digest(p) for p in paths},
        ),
    )


def run(key, arm, slot, plan):
    dest = pilot.WORK / "generation" / arm / key
    dest.mkdir(parents=True, exist_ok=False)
    t, left = load_point(key)
    wire = read(SAVE / key / (arm + ".json"))
    if wire != json.loads(json.dumps(decision_wire(t, left, arm))):
        raise ValueError("changed input")
    llm = Local(
        pilot.WORK / f"runtime-Q-{slot}/inference.sock", dest, left, plan["model"], plan["seed"]
    )
    response = llm("OSA", wire)
    try:
        result = parse(response, wire)
    except (ValueError, KeyError, TypeError, IndexError, AttributeError) as err:
        result = dict(action="invalid", error=str(err)[:160])
    label = result.get("option", result.get("schedule", "none"))
    dims = apply(t, alternatives(t, left)[label]) if label != "none" else []
    if bool(dims) != (result["action"] == "CHANGE"):
        raise ValueError("inconsistent decision")
    write(
        dest / "decision.json",
        dict(
            key=key,
            condition=arm,
            decision=result,
            dimensions=dims,
            order=t.queue,
            tokens=llm.used,
            response_id=response.get("id"),
            finish_reason=response["choices"][0]["finish_reason"],
        ),
    )


def summarize(plan):
    results = []
    for k, a in plan["jobs"]:
        path = pilot.WORK / "generation" / a / k / "decision.json"
        results.append(
            read(path) if path.exists() else dict(key=k, condition=a, technical_unknown=True)
        )
    write(pilot.WORK / "summary.json", results)
    pilot.log("finished", unknown=sum("technical_unknown" in r for r in results))


if __name__ == "__main__":
    os.umask(0o077)
    if not os.getuid():
        raise RuntimeError("ordinary user only")
    configure("v340", HERE)
    op, *args = sys.argv[1:]
    if op == "freeze":
        freeze()
        sys.exit()
    plan = read(PLAN)
    for path, s in plan["files"].items():
        if digest(ROOT / path) != s:
            raise ValueError(path)
    if op == "launch":
        pilot.launch()
    elif op == "queue":
        pilot.queue(plan, decision_summary=summarize)
    elif op == "serve":
        import serve_local_v318

        serve_local_v318.main("Q", args[0], "v340", args[1], "shared", kv_bytes=13 * 1024**3)
    elif op == "generate" and args[:2] in plan["jobs"]:
        run(*args, plan)
    else:
        raise ValueError(op)
