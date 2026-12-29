"""Command line. Exit codes: 0 no rollback, 2 bad input, 3 rolled back, 4 unfit data, 5 bad trace."""

import argparse
import json
import sys
from pathlib import Path

from canarywatch.domain import array_digest
from canarywatch.providers import FaultyScorer
from canarywatch.synthetic import SHIFTS, generate
from canarywatch.telemetry import Recorder, TraceError, read_trace
from canarywatch.topologies import (
    CanaryController,
    build_monitor,
    calibration_rows,
    fit_baseline,
    register_data,
    replay,
)
from canarywatch.tracking import LineageError, LineageTracker

ARMS = {"control": False, "treatment": True}


def run(args: argparse.Namespace) -> int:
    if not 1 <= args.claims <= 20_000 or args.stream < 0:
        raise ValueError("claims must be 1 to 20000")
    if args.shift and not 0 <= args.change_at < args.claims:
        raise ValueError("the shift must start inside the stream")
    enabled = ARMS[args.arm]
    args.out.mkdir(parents=True, exist_ok=True)
    tracker = LineageTracker(str(args.out / "lineage.sqlite"))
    monitor_id = register_data(tracker, args.calibration_age)
    calibration = calibration_rows()
    batch = generate("validation", args.stream, args.claims, args.shift, args.change_at)

    def fault(call: int) -> float | None:
        crashed = args.crash_at is not None and call >= args.crash_at
        return None if crashed else float(batch.candidate_offset[call])

    recorder = Recorder(
        args.out, {"innovation_enabled": enabled, "calibration_sha256": array_digest(calibration)}
    )
    controller = CanaryController(
        fit_baseline(),
        FaultyScorer(fit_baseline().candidate, fault),
        lambda: build_monitor(enabled, calibration),
        recorder,
        is_calibration=lambda ref: tracker.contains("calibration-0", ref),
        on_alarm=lambda claim, suspects: tracker.record_alarm(monitor_id, claim, suspects),
    )
    decisions = [controller.handle(batch.claim(i)) for i in range(args.claims)]
    seal = recorder.close()
    entry = tracker.report()[-1]
    report = {
        "arm": args.arm,
        "claims": len(decisions),
        "canary_decisions": sum(d.served_by == "candidate" for d in decisions),
        "sent_to_investigator": sum(d.route == "investigate" for d in decisions),
        "rolled_back": controller.rolled_back,
        "reason": controller.reason,
        "rolled_back_at_claim": entry["alarm_at"],
        "suspects": entry["suspects"],
        "trace_seal": seal,
    }
    print(json.dumps(report, indent=1))
    return 3 if controller.rolled_back else 0


def replay_command(args: argparse.Namespace) -> int:
    header, steps = read_trace(args.out / "trace.jsonl")
    claim = replay(header, steps, None if args.arm is None else ARMS[args.arm])
    print(json.dumps({"claims": len(steps), "rolled_back_at_claim": claim}))
    return 0 if claim is None else 3


def lineage(args: argparse.Namespace) -> int:
    path = args.out / "lineage.sqlite"
    if not path.exists():
        raise ValueError(f"no lineage in {args.out}")
    print(json.dumps(LineageTracker(str(path)).report(), indent=1))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="canarywatch", description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("canary-run"), help="directory for logs")
    commands = parser.add_subparsers(required=True)
    p = commands.add_parser("run", help="serve a synthetic stream of claims")
    p.add_argument("--claims", type=int, default=2000)
    p.add_argument("--shift", choices=SHIFTS)
    p.add_argument("--change-at", type=int, default=500)
    p.add_argument("--arm", choices=ARMS, default="treatment")
    p.add_argument("--stream", type=int, default=0)
    p.add_argument("--crash-at", type=int, help="candidate fails from this call on")
    p.add_argument("--calibration-age", type=int, default=10, help="age of the calibration claims in days")
    p.set_defaults(func=run)
    p = commands.add_parser("replay", help="rerun a trace, optionally with the other arm")
    p.add_argument("--arm", choices=ARMS)
    p.set_defaults(func=replay_command)
    commands.add_parser("lineage", help="show the data behind each monitor").set_defaults(func=lineage)
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except LineageError as error:
        print(f"refused: {error}", file=sys.stderr)
        return 4
    except (TraceError, FileNotFoundError) as error:
        print(f"trace refused: {error}", file=sys.stderr)
        return 5
    except ValueError as error:
        print(f"bad input: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
