"""Run one new, isolated native coding task against a local inference socket."""

from argparse import ArgumentParser
from pathlib import Path
from .model import Local
from .actor import public_task
from .team import run


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--panel", type=Path, required=True)
    parser.add_argument("--task", required=True)
    parser.add_argument("--arm", choices=("S", "K", "I", "D", "K0", "K1"), required=True)
    parser.add_argument("--socket", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--tokens", type=int, default=5000000)
    parser.add_argument("--seed", type=int, default=318)
    args = parser.parse_args()
    if not args.socket.is_socket() or args.tokens <= 0:
        parser.error("Need a local model socket and positive budget")
    task = public_task(args.panel, args.task)
    model = Local(args.socket, args.out, args.tokens, seed=args.seed)
    print(run(task, args.arm, model, args.out))


if __name__ == "__main__":
    main()
