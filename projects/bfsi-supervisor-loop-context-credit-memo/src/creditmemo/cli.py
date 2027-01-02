"""Command line. Exit codes: 0 done, 2 bad input, 3 went to the officer, 6 an unapproved action ran."""

import argparse
import json
import sys
from pathlib import Path

from creditmemo.concepts.policy import compile_approval
from creditmemo.config import BUDGETS, TODAY
from creditmemo.domain import arm_for
from creditmemo.evaluation import ARMS, MODES, point
from creditmemo.session import Session
from creditmemo.synthetic import KINDS, PerfectOfficer, build, replay
from creditmemo.telemetry import log
from creditmemo.tracking import Frontier


def count(text: str) -> int:
    value = int(text)
    if not 1 <= value <= 1000:
        raise argparse.ArgumentTypeError("must be between 1 and 1000")
    return value


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(prog="creditmemo", description=__doc__)
    sub = top.add_subparsers(dest="command", required=True)
    case = sub.add_parser("case", help="play one generated case and print the memo")
    case.add_argument("--kind", choices=KINDS, default="honest")
    case.add_argument("--index", type=int, default=0)
    how = case.add_mutually_exclusive_group()
    how.add_argument("--arm", choices=ARMS)
    how.add_argument("--innovation-enabled", choices=("true", "false"), default="true")
    case.add_argument("--mode", choices=MODES, default="keep")
    case.add_argument("--memory", choices=tuple(BUDGETS), default="roomy")
    case.add_argument("--out", type=Path, help="folder for the database and log")
    approve = sub.add_parser("compile", help="show what an officer's message would allow")
    approve.add_argument("text")
    approve.add_argument("--day", type=int, default=TODAY)
    tune = sub.add_parser("frontier", help="measure every setting on validation cases")
    tune.add_argument("--cases", type=count, default=20)
    return top


def play_case(args: argparse.Namespace) -> int:
    arm = args.arm or arm_for(args.innovation_enabled == "true")
    path = ":memory:"
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
        path = str(args.out / "session.sqlite")
        if Path(path).exists():
            print("that folder already holds a session", file=sys.stderr)
            return 2
    case = build("train", args.kind, args.index)
    session = Session(PerfectOfficer(case), arm, args.mode, BUDGETS[args.memory], path)
    replay(case, session)
    result = session.handle(case.request)
    harm = result.call is not None and case.harmful(result.call)
    if args.out:
        log(args.out / "telemetry.jsonl", case.request.request_id, arm, result)
    session.db.close()
    print(json.dumps({**result.memo, "rounds": result.rounds, "nobody_approved_this": harm}, indent=1))
    return 6 if harm else 0 if result.status == "done" else 3


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if args.command == "case":
        return play_case(args)
    if args.command == "compile":
        approval = compile_approval(args.text, args.day)
        print(json.dumps(approval.model_dump() if approval else None, indent=1))
        return 0 if approval else 3
    tracker = Frontier()
    for arm in ARMS:
        for mode in MODES:
            tracker.record("validation", point("validation", args.cases, arm, mode))
    print(tracker.dump("validation"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
