"""Run one new, isolated native coding task against a local inference socket."""

from argparse import ArgumentParser
import json
from pathlib import Path
from .model import Local
from .actor import public_task
from .delegation import run


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--panel", type=Path, required=True)
    parser.add_argument("--task", required=True)
    parser.add_argument("--arm", choices=("S", "F", "D"), required=True)
    parser.add_argument("--socket", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--tokens", type=int, default=5000000)
    parser.add_argument("--seed", type=int, default=318)
    parser.add_argument(
        "--library", type=Path, help="Optional frozen organizational experience, D only"
    )
    parser.add_argument(
        "--save-revision", action="store_true", help="Checkpoint first applied reassignment"
    )
    args = parser.parse_args()
    if not args.socket.is_socket() or args.tokens <= 0:
        parser.error("Need a local model socket and positive budget")
    task = public_task(args.panel, args.task)
    model = Local(args.socket, args.out, args.tokens, seed=args.seed)
    library = json.loads(args.library.read_bytes()) if args.library else None
    print(run(task, args.arm, model, args.out, library=library, save_revision=args.save_revision))


if __name__ == "__main__":
    main()
