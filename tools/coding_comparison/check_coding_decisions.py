"""Replay the original menus with the actual coding roster. No model and no activation."""

from collections import Counter
import json
from pathlib import Path
from proworksim import software_team_v329 as team


def main():
    root = Path(__file__).resolve().parents[2]
    run = root / "runs/local-v330r2/generation/Q-D"
    art = root / "artifacts/local-v330r2"
    counts = Counter()
    rows = []
    for before in json.loads((art / "menu-audit.json").read_bytes()):
        folder = run / before["task"] / "episode/decisions"
        path = next(p for p in folder.glob("*/state.json") if int(p.parent.name) == before["step"])
        state = json.loads(path.read_bytes())
        original = json.loads(path.with_name("assessment.json").read_bytes())[0]
        held = set(original.get("deferred_for_handoff", []))
        state["member_pool"] = list(team.World.member_pool)
        state["candidates"] = {k: v for k, v in state["candidates"].items() if k not in held}
        packet, products, removed = team.context.menu(state)
        assert "_excluded" not in packet
        shown = set(products)
        old = set(original["menu"]["available"])
        removed_old = {k: removed.get(k, "unknown") for k in old - shown}
        joins = turns = 0
        for k in shown:
            ops = state["candidates"][k]["operations"]
            joins += any(o["operation"] == "JOIN" for o in ops)
            turns += any(o["operation"] == "TURN" and o["member"] == team.D for o in ops)
        counts.update(
            windows=1,
            join=joins,
            join_windows=bool(joins),
            turn=turns,
            turn_windows=bool(turns),
            removed=len(removed_old),
            unexplained=sum(v == "unknown" for v in removed_old.values()),
        )
        rows.append(
            dict(
                task=before["task"],
                step=before["step"],
                old=len(old),
                offered=len(shown),
                joins=joins,
                turns=turns,
                removed=removed_old,
            )
        )
    print(counts)
    assert (
        counts["windows"] == 192 and counts["join"] and counts["turn"] and not counts["unexplained"]
    )
    (art / "repaired-menus.json").write_text(
        json.dumps(dict(counts=counts, rows=rows), indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
