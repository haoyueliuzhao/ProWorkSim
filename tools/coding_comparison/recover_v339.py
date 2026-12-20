"""Resume ONLY invalid O openings with no Worker calls. Never resample the opening."""

from copy import deepcopy
from pathlib import Path
import json
import sys
import os
import time

import native_v339 as pilot
from proworksim_coding import managed
from proworksim_coding.coordination import normalize, IDS

MAIN = pilot.WORK
HOME = pilot.CACHE / "local-v339r1"
HERE = Path(__file__).resolve()
PLAN = pilot.ART / "continuation.json"
PROTOCOL = pilot.read(pilot.PLAN)


def repair(raw, requirements):
    """Discard reflexive edges. Do not guess a missing ID or replace any assigned role."""
    data = deepcopy(raw)
    changes = []
    team = data["team"]
    names = [p["member"] for p in team]
    if len(set(names)) != len(names):
        raise ValueError("duplicate assignments")
    lead = data["integrator"]
    if lead not in names and lead in IDS:
        # A named signer outside the roster is an implicit participant. When
        # no implementer was named, the signer doubles as implementer.
        role = "integrate" if any(p["role"] == "implement" for p in team) else "implement"
        team.append(dict(member=lead, role=role, scope=[], contacts=[], check="none"))
        changes.append(["implicit_integrator", lead, role])
    for p in team:
        name = p["member"]
        if name in p["contacts"]:
            p["contacts"] = [x for x in p["contacts"] if x != name]
            changes.append(["drop_self_contact", name])
        if p.get("after") == name:
            del p["after"]
            changes.append(["drop_self_wait", name])
    if not changes:
        raise ValueError("no recognized defect")
    return normalize(data, requirements, IDS, True), changes


def restore(iid):
    folder = MAIN / "generation/O" / iid
    events = [json.loads(line) for line in (folder / "events.jsonl").read_text().splitlines()]
    if [e["kind"] for e in events] != ["start", "organization"]:
        return None
    e = events[-1]
    if not e["opening"] or e["result"]["status"] != "invalid":
        return None
    if (
        set(p.name for p in (folder / "calls").iterdir()) != {"OSA"}
        or (folder / "prediction.json").exists()
    ):
        return None
    responses = {
        x["id"]: x for p in folder.glob("calls/OSA/*/response.json") if (x := pilot.read(p))
    }
    attempts = e["result"]["attempts"]
    if set(responses) != {a["id"] for a in attempts} or e["used"] != sum(
        x["usage"]["total_tokens"] for x in responses.values()
    ):
        return None
    task = pilot.public_task(pilot.PANEL, iid)
    for a in reversed(attempts):
        try:
            response = responses[a["id"]]
            (choice,) = response["choices"]
            if choice["finish_reason"] == "length":
                continue
            (tool,) = choice["message"]["tool_calls"]
            if tool["function"]["name"] != "organization":
                continue
            output, changes = repair(
                json.loads(tool["function"]["arguments"]), task["requirements"]
            )
            return dict(
                task=iid,
                inherited=e["used"],
                attempts=attempts,
                source=a["id"],
                adjustments=changes,
                decision=output,
            )
        except (TypeError, ValueError, KeyError, AttributeError):
            continue
    return None


def eligible():
    stopped = {
        x["task"]
        for x in map(json.loads, (MAIN / "progress.jsonl").read_text().splitlines())
        if x.get("event") == "generate_end" and x.get("arm") == "O" and x["rc"] != 0
    }
    return {t: r for t in PROTOCOL["tasks"] if t in stopped and (r := restore(t))}


def configure():
    # This is a new process and namespace. The main service and its registry
    # remain untouched. Keep the same 13 GiB inference configuration.
    pilot.WORK = pilot.host.WORK = HOME
    pilot.HERE = HERE
    pilot.LABEL = "local-v339r1"
    pilot.UNIT = "proworksim-native-v339r1"
    pilot.resources.WORK = pilot.ROOT / "runs/r339/placeholder"


def stage():
    if PLAN.exists():
        raise FileExistsError(PLAN)
    cases = eligible()
    if not cases:
        raise ValueError("No eligible stopped openings")
    pilot.write(
        PLAN,
        dict(
            only="O invalid before first Worker",
            original=pilot.digest(pilot.PLAN),
            source=pilot.digest(HERE),
            selection="last repairable complete proposal in attempt order; no new OSA opening; independent supplementary results",
            transformations=[
                "remove reflexive contact or after",
                "include explicitly named absent signer; implementer only when none designated",
            ],
            eligible_at_review=cases,
        ),
    )


def resume(iid, slot):
    case = pilot.read(HOME / "admitted.json")[iid]
    if restore(iid) != case:
        raise ValueError("Invalid source")
    folder = HOME / "generation/O" / iid
    model = pilot.Local(
        HOME / f"runtime-Q-{slot}/inference.sock",
        folder,
        PROTOCOL["team_tokens"],
        PROTOCOL["model"],
        PROTOCOL["seed"],
    )
    model.used = case["inherited"]
    original = managed.decide

    def continuation(model, task, plan, *args):
        if plan is None:
            return dict(
                case["decision"],
                attempts=case["attempts"],
                recovered=True,
                source=case["source"],
                adjustments=case["adjustments"],
            )
        return original(model, task, plan, *args)

    managed.decide = continuation
    result = managed.run(pilot.public_task(pilot.PANEL, iid), "O", model, folder)
    result["inherited"] = case["inherited"]
    result["additional_tokens"] = result["tokens"] - case["inherited"]
    pilot.write(folder / "terminal.json", result)


if __name__ == "__main__":
    os.umask(0o077)
    if not os.getuid():
        raise RuntimeError("ordinary user only")
    op, *args = sys.argv[1:]
    if op == "stage":
        stage()
        sys.exit()
    config = pilot.read(PLAN)
    assert config["source"] == pilot.digest(HERE) and config["original"] == pilot.digest(pilot.PLAN)
    assert all(pilot.digest(pilot.ROOT / p) == s for p, s in PROTOCOL["files"].items())
    configure()
    if op == "launch":
        alias = pilot.resources.WORK.parent
        alias.mkdir(mode=0o700)
        (alias / "local-v339").symlink_to(HOME, target_is_directory=True)
        pilot.launch()
    elif op == "queue":
        pilot.log("waiting_for_primary_release")
        while not (MAIN / "summary.json").exists():
            if (HOME / "PAUSE").exists():
                sys.exit()
            time.sleep(30)
        cases = eligible()
        pilot.write(HOME / "admitted.json", cases)
        available = pilot.cards
        pilot.cards = lambda: available()[: len(cases)]
        pilot.queue(dict(jobs=[[t, "O"] for t in cases]))
    elif op == "serve":
        import serve_local_v318

        serve_local_v318.main(
            "Q", args[0], pilot.PROFILE, args[1], "shared", kv_bytes=PROTOCOL["kv_bytes"]
        )
    elif (
        op in ("score", "generate")
        and args[0] in pilot.read(HOME / "admitted.json")
        and args[1] == "O"
    ):
        if op == "generate":
            resume(args[0], args[2])
        else:
            from prepare_v335 import install_scorer

            install_scorer().score(args[0], "O", pilot.LABEL, pilot.LABEL, frozen_panel=pilot.PANEL)
    else:
        raise ValueError(op)
