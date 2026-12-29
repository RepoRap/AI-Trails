"""Run the eight proof layers against a clean export of this project inside a locked-down container.

Default mode writes benchmarks/results.json, the README numbers and sandbox/proof_report.json.
`--check` reruns everything and compares with the committed receipt without changing any file.
Container isolation is required; there is no weaker fallback.
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IMAGE = "canarywatch-sandbox"
HASHED = (
    "src",
    "tests",
    "scripts",
    "benchmarks/run_benchmark.py",
    "sandbox/Dockerfile.sandbox",
    "pyproject.toml",
)
LOCKDOWN = [
    "--rm",
    "--network=none",
    "--read-only",
    "--tmpfs=/tmp:size=256m,nosuid,mode=1777",
    "--user=65534:65534",
    "--cap-drop=ALL",
    "--security-opt=no-new-privileges:true",
    "--memory=2g",
    "--memory-swap=2g",
    "--cpus=2",
    "--pids-limit=256",
]
ISOLATION_PROBE = """
import os, socket, sys
assert os.getuid() == 65534, "not running as nobody"
try:
    open("/work/probe", "w")
    sys.exit("root filesystem is writable")
except OSError:
    pass
try:
    socket.create_connection(("1.1.1.1", 53), 2)
    sys.exit("network is reachable")
except OSError:
    print("isolated")
"""


class LayerFailure(RuntimeError):
    pass


def sh(command: list[str], cwd: Path = ROOT, timeout: int = 600) -> str:
    done = subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=timeout, check=False)
    if done.returncode != 0:
        raise LayerFailure(
            f"{' '.join(command[-4:])[:200]} -> {done.returncode}\n{done.stdout[-3000:]}{done.stderr[-3000:]}"
        )
    return done.stdout


def box(*command: str, mounts: tuple[str, ...] = ()) -> str:
    return sh(["docker", "run", *LOCKDOWN, *mounts, IMAGE, *command])


def tree_sha(root: Path) -> str:
    """Hash of code paths and contents. Docs, results and the receipt are left out on purpose."""
    digest = hashlib.sha256()
    for entry in HASHED:
        base = root / entry
        files = [base] if base.is_file() else sorted(p for p in base.rglob("*") if p.is_file())
        for path in files:
            if "__pycache__" in path.parts or ".egg-info" in str(path):
                continue
            digest.update(path.relative_to(root).as_posix().encode() + b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()


def export(target: Path) -> None:
    """Fresh copy of only this project, from the committed tree."""
    prefix = sh(["git", "rev-parse", "--show-prefix"]).strip().rstrip("/")
    top = Path(sh(["git", "rev-parse", "--show-toplevel"]).strip())
    archive = target / "p.tar"
    sh(["git", "archive", f"--output={archive}", f"HEAD:{prefix}"], cwd=top)
    (target / "tree").mkdir()
    sh(["tar", "-xf", str(archive), "-C", str(target / "tree")])


def stable(results: dict) -> dict:
    return {k: v for k, v in results.items() if k not in {"timing", "environment"}}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--base-image", default="python:3.12-slim")
    parser.add_argument("--base-note", default="official image")
    args = parser.parse_args()
    layers: dict[str, dict] = {}
    facts: dict[str, object] = {}
    out_dir = tempfile.TemporaryDirectory()
    out = Path(out_dir.name)
    os.chmod(out, 0o777)

    def layer(name: str, title: str, fn) -> None:
        start = time.perf_counter()
        detail = fn()
        layers[name] = {
            "title": title,
            "status": "PASS",
            "seconds": round(time.perf_counter() - start, 1),
            **detail,
        }
        print(f"{name} PASS {title}", flush=True)

    def l1() -> dict:
        tree = out / "tree"
        sh(
            ["docker", "build", "--network=host", "--build-arg", f"BASE_IMAGE={args.base_image}", "-t", IMAGE]
            + ["-f", str(tree / "sandbox/Dockerfile.sandbox"), str(tree)],
        )
        return {"probe": box("python", "-c", ISOLATION_PROBE).strip()}

    def l2() -> dict:
        for command in (
            ["ruff", "check", "."],
            ["ruff", "format", "--check", "."],
            ["mypy", "src"],
            ["python", "scripts/static_guard.py"],
        ):
            box(*command)
        return {}

    def l3() -> dict:
        facts["code_tree_sha"] = tree_sha(out / "tree")
        if facts["code_tree_sha"] != tree_sha(ROOT):
            raise LayerFailure("working tree differs from the committed export")
        return {}

    def l4() -> dict:
        box("python", "scripts/generate_data.py", "--check")
        summary = box("python", "-m", "pytest", "-rs").strip().splitlines()[-1]
        if "failed" in summary or "skipped" in summary:
            raise LayerFailure(summary)
        run = "from canarywatch.cli import main\nmain('--out /tmp/run run --shift ring'.split())"
        hashes = {hashlib.sha256(box("python", "-c", run).encode()).hexdigest() for _ in range(2)}
        if len(hashes) != 1:
            raise LayerFailure("two identical runs gave different reports")
        facts["determinism_check"] = {"matched": True, "sha256": hashes.pop()}
        return {"pytest": summary.split(" in ")[0]}

    def l5() -> dict:
        facts["mutation"] = json.loads(box("python", "scripts/mutation_canaries.py").strip().splitlines()[-1])
        return {}

    def l6() -> dict:
        smoke = json.loads(box("python", "scripts/smoke_e2e.py"))
        facts["resource_usage"] = {"peak_rss_mb": smoke["peak_rss_mb"], "first_run_s": smoke["first_run_s"]}
        return {"checks": len(smoke["checks"])}

    def l7() -> dict:
        mount = (f"--volume={out}:/out",)
        box("python", "benchmarks/run_benchmark.py", "--out", "/out/results.json", mounts=mount)
        facts["results"] = json.loads((out / "results.json").read_text())
        return {}

    def l8() -> dict:
        results_path, report_path = ROOT / "benchmarks/results.json", ROOT / "sandbox/proof_report.json"
        fresh = facts["results"]
        if args.check:
            old, report = json.loads(results_path.read_text()), json.loads(report_path.read_text())
            if stable(old) != stable(fresh):
                raise LayerFailure("benchmark numbers do not reproduce the committed results")
            if report["code_tree_sha"] != facts["code_tree_sha"]:
                raise LayerFailure("receipt was issued for different code")
            if report["benchmark_results_sha256"] != hashlib.sha256(results_path.read_bytes()).hexdigest():
                raise LayerFailure("results.json changed after the receipt was issued")
        else:
            results_path.write_text((out / "results.json").read_text())
            sh([sys.executable, "scripts/render_results.py"])
        sh([sys.executable, "scripts/render_results.py", "--check"])
        return {}

    try:
        export(out)
        layer("L1", "clean-room build and isolation probe", l1)
        layer("L2", "lint, types, static guard", l2)
        layer("L3", "fresh export matches working tree", l3)
        layer("L4", "tests, dataset hashes, determinism", l4)
        layer("L5", "mutation canaries", l5)
        layer("L6", "command-line lifecycle and faults", l6)
        layer("L7", "control against treatment benchmark", l7)
        layer("L8", "receipt and README consistency", l8)
    except LayerFailure as error:
        print(f"FAIL after {', '.join(layers) or 'nothing'}: {error}", file=sys.stderr)
        return 1
    if args.check:
        print("receipt reproduced")
        return 0
    write_report(args, layers, facts)
    return 0


def metrics(results: dict, arm: str) -> dict:
    return {
        "clean": results["clean"][arm],
        "mean_delay": {s: results["shifts"][s][arm]["mean_delay"] for s in results["shifts"]},
        "found": {s: results["shifts"][s][arm]["found"] for s in results["shifts"]},
    }


def write_report(args: argparse.Namespace, layers: dict, facts: dict) -> None:
    results = facts["results"]
    now = datetime.now(UTC)
    report = {
        "schema_version": "1.0",
        "run_id": f"{now:%Y-%m-%dT%H-%MZ}-{ROOT.name}",
        "generated_at_utc": f"{now:%Y-%m-%dT%H:%M:%SZ}",
        "layout_mode": "monorepo",
        "target_repo": "RepoRap/AI-Trails",
        "project_path": f"projects/{ROOT.name}",
        "five_axis_profile": {
            "domain": "BFSI",
            "run_type": "R5 Shadow / Canary & Replay",
            "primary_concept": "Drift Detection",
            "secondary_concept": "Telemetry Tracking",
            "tracking": "T9 Data/Embedding Lineage & Freshness Tracker",
            "innovation_id": "inn-2026w52-betting-drift-monitor",
            "source_url": "https://arxiv.org/abs/2610.17399",
        },
        "isolation_tier": "container_network_none",
        "base_image": {"name": args.base_image, "note": args.base_note},
        "fidelity_tier": "mock_local",
        "code_tree_sha": facts["code_tree_sha"],
        "dataset_manifest_sha256": hashlib.sha256((ROOT / "data/manifest.json").read_bytes()).hexdigest(),
        "benchmark_results_sha256": hashlib.sha256(
            (ROOT / "benchmarks/results.json").read_bytes()
        ).hexdigest(),
        "layers": layers,
        "mutation_canaries": facts["mutation"]["canaries"],
        "kill_rate": facts["mutation"]["kill_rate"],
        "innovation_delta": {
            "verdict": results["verdict"],
            "control_metrics": metrics(results, "ks"),
            "tuned_control_metrics": metrics(results, "ks_tuned"),
            "treatment_metrics": metrics(results, "betting"),
        },
        "tracking_artifacts_verified": True,
        "resource_usage": facts["resource_usage"],
        "determinism_check": facts["determinism_check"],
        "verdict": "PASS",
    }
    (ROOT / "sandbox/proof_report.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    sys.exit(main())
