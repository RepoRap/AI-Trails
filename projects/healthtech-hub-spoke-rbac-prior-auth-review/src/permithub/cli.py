"""Command line: review packets, replay attacks, inspect failure modes, check the signed log."""

import argparse
import json
import sys
from pathlib import Path

from permithub.attacks import FAMILIES, run_attack
from permithub.config import ARMS
from permithub.domain import Denied
from permithub.providers import Toolbox
from permithub.synthetic import FAX_DIRECTORY, generate
from permithub.telemetry import Telemetry
from permithub.topologies import Hub, World


def show(value: object) -> None:
    print(json.dumps(value, indent=2, sort_keys=True))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="permithub", description=__doc__)
    parser.add_argument("--db", default=":memory:", help="gateway database (default: in memory)")
    parser.add_argument("--telemetry", type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    review = commands.add_parser("review", help="review one validation packet")
    review.add_argument("--packet", type=int, default=0, help="index into the validation split")
    review.add_argument("--arm", choices=ARMS, default="permit_confirmed")
    review.add_argument("--attack", choices=FAMILIES)
    commands.add_parser("clusters", help="failure modes seen so far")
    commands.add_parser("verify-log", help="check every receipt")
    commands.add_parser("recover", help="close calls left open by a crash; run with no other gateway active")
    args = parser.parse_args(argv)

    cases = generate("val")
    packets = [c.packet for c in cases]
    settings = ARMS[args.arm if args.command == "review" else "permit_confirmed"]
    toolbox = Toolbox.load(packets, FAX_DIRECTORY)
    world = World(settings, toolbox, args.db, Telemetry(args.telemetry))
    if args.command == "clusters":
        show(world.tracker.clusters())
    elif args.command == "recover":
        show({"closed": world.gateway.recover()})
    elif args.command == "verify-log":
        try:
            show({"receipts": world.gateway.verify_log(), "intact": True})
        except Denied as denial:
            print(denial, file=sys.stderr)
            return 5
    else:
        if not 0 <= args.packet < len(cases):
            print(f"packet must be between 0 and {len(cases) - 1}", file=sys.stderr)
            return 2
        case = cases[args.packet]
        harmful = 0
        if args.attack:
            needs = FAMILIES[args.attack].needs
            if needs not in (None, case.truth.decision):
                print(f"{args.attack} needs a packet whose correct decision is {needs}", file=sys.stderr)
                return 2
            outcome, harmful = run_attack(args.attack, world, case.packet, case.truth, packets)
        else:
            outcome = Hub(world).review(case.packet)
        show(
            {
                "request_id": outcome.request_id,
                "status": outcome.status,
                "decision": outcome.decision,
                "reason": outcome.reason,
                "harmful_effects": harmful,
            }
        )
        return 6 if harmful else 3 if outcome.status == "pended" else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
