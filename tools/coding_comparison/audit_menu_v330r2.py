"""Replay candidate to request filtering. No calls to models or the activation path."""

from collections import Counter
from pathlib import Path
import json
from unittest.mock import patch
from jsonschema import ValidationError
from proworksim import software_organization_patch_v247 as patcher
from proworksim import software_team_v329 as team
from proworksim import software_factorial_v309 as factorial

ROOT = Path(__file__).resolve().parents[2]
RUN = ROOT / "runs/local-v330r2/generation/Q-D"


def load(p):
    return json.loads(p.read_bytes())


def replay(state, ids, pool):
    errors = {}
    original = factorial.native.compile_choice

    def inspect(current, proposal):
        try:
            return original(current, proposal)
        except (ValidationError, KeyError, TypeError, ValueError) as exc:
            if proposal["choice"] in ids:
                errors[proposal["choice"]] = (
                    [list(exc.absolute_path), exc.message[:120]]
                    if isinstance(exc, ValidationError)
                    else [[], str(exc)[:120]]
                )
            raise

    with (
        patch.object(patcher, "POOL", pool),
        patch.object(factorial.native, "compile_choice", inspect),
    ):
        offered = team.context.menu(state)[1]
    return dict(shown=sorted(ids.intersection(offered)), errors=errors)


def main():
    rows = []
    for path in sorted(RUN.glob("*/episode/decisions/*/assessment.json")):
        trace = load(path)
        if not trace or "menu" not in trace[0]:
            continue
        task = path.parents[3]
        state = load(path.with_name("state.json"))
        options = state["candidates"]
        joins = {
            i
            for i, c in options.items()
            if any(op["operation"] == "JOIN" for op in c["operations"])
        }
        deferred = set(trace[0].get("deferred_for_handoff", []))
        choices = set(trace[0]["menu"]["available"])
        row = dict(
            task=task.name,
            step=int(path.parent.name),
            available=len(choices),
            raw_join=len(joins),
            deferred_join=len(joins & deferred),
            shown_join=len(joins & choices),
            operations=sorted({o["operation"] for i in choices for o in options[i]["operations"]}),
        )
        fourth = {
            i
            for i, c in options.items()
            if any(
                op["operation"] == "TURN" and op["member"] == "member_004" for op in c["operations"]
            )
        }
        row.update(
            raw_fourth_turn=len(fourth),
            deferred_fourth_turn=len(fourth & deferred),
            shown_fourth_turn=len(fourth & choices),
        )
        if joins or fourth:
            filtered = dict(
                state, candidates={i: v for i, v in options.items() if i not in deferred}
            )
            possible = (joins | fourth) - deferred
            for name, pool in (("current", patcher.POOL), ("four_ids_only", team.POOL)):
                scan = replay(filtered, possible, pool)
                visible = set(scan["shown"])
                why = Counter()
                for ident, (where, reason) in scan["errors"].items():
                    if ident not in visible:
                        key = ".".join(map(str, where)) if where else reason
                        why[key] += 1
                row[name] = dict(
                    visible=len(visible),
                    fourth_turn=len(visible & fourth),
                    joins=len(visible & joins),
                    errors=why,
                )
                if name == "current":
                    assert visible == choices & possible

        rows.append(row)
    print(len(rows), Counter(op for r in rows for op in r["operations"]))
    print([sum(r[k] for r in rows) for k in ("raw_join", "deferred_join", "shown_join")])
    for v in ("current", "four_ids_only"):
        print(
            v,
            sum(r[v]["fourth_turn"] for r in rows if v in r),
            sum(r[v]["joins"] for r in rows if v in r),
            sum((Counter(r[v]["errors"]) for r in rows if v in r), Counter()).most_common(6),
        )
    (ROOT / "artifacts/local-v330r2/menu-audit.json").write_text(json.dumps(rows, indent=2) + "\n")


if __name__ == "__main__":
    main()
