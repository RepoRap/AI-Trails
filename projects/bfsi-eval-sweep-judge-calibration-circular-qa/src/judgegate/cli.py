"""Command line entry point.

Exit codes: 0 released or informational success, 2 usage or integrity error, 3 blocked, 4 test-split reuse.
"""

import argparse
import json
import os
import sys
from pathlib import Path

from pydantic import ValidationError

from .concepts.calibration import labels_needed_per_class
from .config import GateConfig
from .domain import build_corpus
from .telemetry import Telemetry
from .topologies import SYSTEMS, JudgeSweep
from .tracking import Registry, TestReuseError


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="judgegate", description=__doc__.splitlines()[0] if __doc__ else "")
    parser.add_argument("--db", type=Path, default=Path(os.environ.get("JUDGEGATE_DB", "judgegate.sqlite")))
    telemetry = os.environ.get("JUDGEGATE_TELEMETRY")
    parser.add_argument("--telemetry", type=Path, default=Path(telemetry) if telemetry else None)
    sub = parser.add_subparsers(dest="command", required=True)
    evaluate = sub.add_parser("evaluate", help="run the sweep for one assistant version")
    evaluate.add_argument("--system", choices=sorted(SYSTEMS), required=True)
    evaluate.add_argument("--release", action="store_true", help="request a release, not a shadow run")
    evaluate.add_argument("--control", action="store_true", help="use the uncorrected gate")
    evaluate.add_argument("--tau", type=float, default=0.85)
    evaluate.add_argument("--labels-per-class", type=int, default=150)
    sub.add_parser("runs", help="list recorded runs")
    compare = sub.add_parser("compare", help="show fields that differ between two runs")
    compare.add_argument("left")
    compare.add_argument("right")
    plan = sub.add_parser("plan", help="calibration labels needed per class for a target interval")
    for name in ("--tpr", "--fpr", "--rate", "--half-width"):
        plan.add_argument(name, type=float, required=True)
    plan.add_argument("--n-eval", type=int, default=2000)
    return parser


def _evaluate(args: argparse.Namespace, registry: Registry) -> int:
    config = GateConfig(
        innovation_enabled=not args.control, tau=args.tau, calibration_per_class=args.labels_per_class
    )
    sweep = JudgeSweep(build_corpus(seed=config.seed), config, registry, Telemetry(args.telemetry))
    report = sweep.run(SYSTEMS[args.system], release=args.release)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 3 if report["decision"] == "BLOCK" else 0


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    registry = Registry(args.db)
    try:
        if args.command == "evaluate":
            return _evaluate(args, registry)
        if args.command == "runs":
            print("\n".join(registry.run_ids()))
        elif args.command == "compare":
            print(json.dumps(registry.compare(args.left, args.right), indent=2))
        else:
            print(labels_needed_per_class(args.tpr, args.fpr, args.rate, args.n_eval, args.half_width))
        return 0
    except TestReuseError as error:
        print(f"refused: {error}", file=sys.stderr)
        return 4
    except (ValidationError, ValueError, KeyError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    finally:
        registry.close()


if __name__ == "__main__":
    sys.exit(main())
