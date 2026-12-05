"""Export blinded packets or record an already completed blind judgment, without model calls."""

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from organization_learning_v280 import read, save, identity
from study_conditional_experience_v291 import DEST, BASE
from proworksim.software_organization_reference_packet import (
    need_packet,
    seal_need,
    choice_packet,
    RATERS,
)


def main():
    cli = argparse.ArgumentParser()
    sub = cli.add_subparsers(dest="cmd", required=True)
    sub.add_parser("replay")
    for name in ("need", "seal", "options"):
        parser = sub.add_parser(name)
        parser.add_argument("state", type=Path)
        parser.add_argument("output", type=Path)
        if name != "need":
            parser.add_argument("rater", choices=RATERS)
            parser.add_argument("ballots", type=Path)
    args = cli.parse_args()
    if args.cmd == "replay":
        rows = []
        for f in sorted((BASE / "v288/states").glob("*.json")):
            p = need_packet(read(f))
            rows.append(
                dict(
                    state_index=int(f.stem),
                    packet_sha256=identity(p),
                    site=p["site"],
                    source_fields=sorted(p["source_refs"]),
                )
            )
        save(
            DEST / "two-stage-reference-replay.json",
            dict(
                stage_one_constructed=len(rows),
                distinct=len({r["site"] for r in rows}),
                rows=rows,
                new_votes=0,
                real_stage_two_packets=0,
            ),
        )
        return
    state = read(args.state)
    if args.cmd == "need":
        data = need_packet(state)
    elif args.cmd == "seal":
        data = seal_need(need_packet(state), args.rater, read(args.ballots))
    else:
        data = choice_packet(state, read(args.ballots), args.rater)
    if args.output.exists() and read(args.output) != data:
        raise ValueError("Refusing to replace a different sealed packet")
    save(args.output, data)


if __name__ == "__main__":
    main()
