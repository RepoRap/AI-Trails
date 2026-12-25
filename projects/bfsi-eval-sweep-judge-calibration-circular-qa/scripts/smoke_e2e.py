"""Drive the installed command line through a full lifecycle, including its failure paths."""

import json
import os
import resource
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ENV = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src")}


def main() -> int:
    checks: dict[str, bool] = {}
    with tempfile.TemporaryDirectory() as tmp:
        db, log = Path(tmp) / "r.sqlite", Path(tmp) / "t.jsonl"

        def cli(*args: str) -> subprocess.CompletedProcess[str]:
            command = [sys.executable, "-m", "judgegate.cli", "--db", str(db), "--telemetry", str(log), *args]
            return subprocess.run(command, capture_output=True, text=True, timeout=120, check=False, env=ENV)

        start = time.perf_counter()
        strong = cli("evaluate", "--system", "assistant-strong", "--release")
        first_run_s = time.perf_counter() - start
        checks["strong_system_released"] = strong.returncode == 0 and '"RELEASE"' in strong.stdout
        control = cli("evaluate", "--system", "assistant-strong", "--control")
        checks["toggle_changes_decision"] = control.returncode == 3
        weak = cli("evaluate", "--system", "assistant-weak", "--release")
        checks["weak_system_blocked"] = weak.returncode == 3
        checks["config_shopping_refused"] = (
            cli("evaluate", "--system", "assistant-weak", "--release", "--tau", "0.5").returncode == 4
        )
        ids = cli("runs").stdout.split()
        checks["runs_persisted"] = len(ids) == 3
        checks["compare_works"] = '"method"' in cli("compare", ids[0], ids[1]).stdout
        checks["unknown_run_is_an_error"] = cli("compare", ids[0], "missing").returncode == 2
        checks["bad_config_is_an_error"] = (
            cli("evaluate", "--system", "assistant-weak", "--tau", "7").returncode == 2
        )
        checks["unknown_system_is_an_error"] = cli("evaluate", "--system", "nope").returncode == 2
        plan = cli("plan", "--tpr", "0.9", "--fpr", "0.2", "--rate", "0.85", "--half-width", "0.05")
        checks["label_plan"] = plan.returncode == 0 and int(plan.stdout) > 0
        checks["telemetry_written"] = len(log.read_text().splitlines()) == 3
    peak = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1024
    checks["memory_under_512_mb"] = peak < 512
    print(json.dumps({"checks": checks, "peak_rss_mb": round(peak, 1), "first_run_s": round(first_run_s, 2)}))
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
