"""Command line. Exit codes: 0 fine, 2 bad input, 3 error budget overspent, 4 journal refused."""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from codecache.domain import Request
from codecache.providers import Coder, FaultyCoder, RuleCoder
from codecache.reference import embedder
from codecache.synthetic import SCENARIOS, generate
from codecache.telemetry import Telemetry
from codecache.topologies import JournalError, Pipeline

ARMS = {"control": False, "treatment": True}


def open_pipeline(args: argparse.Namespace, coder: Coder) -> Pipeline:
    args.out.mkdir(parents=True, exist_ok=True)
    return Pipeline(
        str(args.out / "journal.sqlite"),
        coder,
        embedder(),
        innovation_enabled=ARMS[args.arm],
        code_set=args.code_set,
        telemetry=Telemetry(args.out / "telemetry.jsonl"),
    )


def run(args: argparse.Namespace) -> int:
    if not 1 <= args.notes <= 20_000 or args.stream < 0:
        raise ValueError("notes must be 1 to 20000 and stream 0 or more")
    stream = generate("validation", args.stream, args.notes, args.scenario, args.notes // 2)
    coder = RuleCoder()
    down = FaultyCoder(coder, lambda call: args.coder_down_at is not None and call >= args.coder_down_at)
    pipeline = open_pipeline(args, down)
    sources: Counter[str] = Counter()
    for i, request in enumerate(stream.requests):
        coder.updated = args.scenario == "silent_update" and i >= args.notes // 2
        # Built anew because model_copy would skip the check on the hospital name.
        named = Request(**{**request.model_dump(), "hospital": args.hospital})
        sources[pipeline.handle(named).source] += 1
    report = pipeline.economics.report(args.hospital)
    state = pipeline.policy(args.hospital).state()
    print(json.dumps({"arm": args.arm, "sources": sources, "economics": report, "cache": state}, indent=1))
    return 3 if report["alert"] else 0


def code(args: argparse.Namespace) -> int:
    pipeline = open_pipeline(args, RuleCoder())
    request = Request(
        request_id=args.request_id, hospital=args.hospital, patient_name=args.patient, note=args.note
    )
    print(pipeline.handle(request).model_dump_json())
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="codecache", description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("coding-run"), help="directory for journal and logs")
    parser.add_argument("--arm", choices=ARMS, default="treatment")
    parser.add_argument("--hospital", default="north")
    parser.add_argument("--code-set", default="2026.1")
    commands = parser.add_subparsers(required=True)
    p = commands.add_parser("run", help="code a synthetic stream; running it again resumes")
    p.add_argument("--notes", type=int, default=2000)
    p.add_argument("--stream", type=int, default=0)
    p.add_argument("--scenario", choices=SCENARIOS, default="steady")
    p.add_argument("--coder-down-at", type=int, help="coder fails from this call on")
    p.set_defaults(func=run)
    p = commands.add_parser("code", help="code one note")
    p.add_argument("--request-id", required=True)
    p.add_argument("--patient", required=True)
    p.add_argument("--note", required=True)
    p.set_defaults(func=code)
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except JournalError as error:
        print(f"journal refused: {error}", file=sys.stderr)
        return 4
    except ValueError as error:
        print(f"bad input: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
