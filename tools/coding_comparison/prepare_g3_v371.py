"""Preflight only the G3 environments without changing G1/G2 inputs or launching models."""

from pathlib import Path
import os
import json

import prepare_v371 as prepare


def select(sequence, panel, earlier, controls):
    tasks = sequence["groups"]["G3"]
    if len(tasks) != len(set(tasks)) or len(tasks) != 30 or set(tasks) & set(earlier):
        raise ValueError("G3 task overlap")
    reserved = {iid for items in sequence["groups"].values() for iid in items}
    spare = iter(iid for iid in panel["spare"] if iid not in reserved and iid not in earlier)
    order, substitutions = [], []
    for task in tasks:
        current = task
        while current in controls and not controls[current]["ok"]:
            row = controls[current]
            if not row["repo"] or any(type(row[k]) is not bool for k in ("empty", "gold")):
                raise RuntimeError(
                    f"Unresolved preflight for {current}; investigate before replacing"
                )
            replacement = next(spare, None)
            if not replacement:
                raise RuntimeError("No unused alternates")
            substitutions.append([current, replacement])
            current = replacement
        order.append(current)
    if len(set(order)) != 30:
        raise ValueError("Repeated replacement")
    return order, substitutions


def main():
    os.umask(0o077)
    if not os.getuid() or not (Path.cwd() / "runs/benchmark-intake-20261130").is_dir():
        raise ValueError("Run from ordinary data checkout")
    root = prepare.ART
    sequence = prepare.read(root / "sequence.json")
    panel = prepare.read(prepare.PANEL)
    earlier = prepare.read(root / "controls.json")
    # Keep the original grading entrypoint, frozen panel and per-issue score namespace.
    # Only the newly produced control summary lives in the separate directory.
    dest = root / "G3"
    dest.mkdir(exist_ok=True)
    prepare.ART = dest
    control = dest / "controls.json"
    while True:
        records = prepare.read(control) if control.exists() else {}
        tasks, changes = select(sequence, panel, earlier, records)
        missing = [i for i in tasks if i not in records]
        if not missing:
            break
        prepare.controls(missing)
    selected = dict(stage="G3", tasks=tasks, substitutions=changes, model_calls=0)
    final = dest / "admitted.json"
    if final.exists():
        if prepare.read(final) != selected:
            raise RuntimeError("Existing admission differs")
        return
    with final.open("x") as out:
        json.dump(selected, out, indent=2)
        out.write("\n")


if __name__ == "__main__":
    main()
