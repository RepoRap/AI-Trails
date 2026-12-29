"""Static checks that linters do not cover: placeholders, empty tests, secrets, stray network use."""

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLACEHOLDER = re.compile("|".join(("TO" + "DO", "FIX" + "ME", "NotImplemented" + "Error")))
SECRET = re.compile(
    r"ghp_\w{20}|github_pat_\w{20}|\bsk-\w{20}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY"
)
HOST_PATH = re.compile(r"/(?:home|Users)/\w+/|/root/")
NETWORK = {"socket", "http", "urllib", "requests", "httpx", "aiohttp", "ftplib"}


def imports(tree: ast.AST) -> set[str]:
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module.split(".")[0])
    return names


def has_check(test: ast.FunctionDef) -> bool:
    for node in ast.walk(test):
        if isinstance(node, ast.Assert):
            if not isinstance(node.test, ast.Constant):
                return True
        elif isinstance(node, ast.With) and "raises" in ast.unparse(node.items[0]):
            return True
    return False


def check_python(path: Path, text: str) -> list[str]:
    problems, tree, rel = [], ast.parse(text), path.relative_to(ROOT)
    if rel.parts[0] == "src":
        if PLACEHOLDER.search(text):
            problems.append(f"{rel}: placeholder")
        if NETWORK & imports(tree) and path.name != "providers.py":
            problems.append(f"{rel}: network import outside providers")
        if "sleep(" in text:
            problems.append(f"{rel}: sleep in core code")
        if re.search(r"\.fraud\b", text) and path.name not in {
            "synthetic.py",
            "providers.py",
            "topologies.py",
        }:
            problems.append(f"{rel}: fraud label read outside data generation and training")
        if "synthetic" in text and "concepts" in rel.parts:
            problems.append(f"{rel}: a monitor imports the generator")
    if "projects." in " ".join(imports(tree)):
        problems.append(f"{rel}: imports another project")
    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler):
            silent = all(isinstance(b, ast.Pass) for b in node.body)
            if node.type is None or silent:
                problems.append(f"{rel}:{node.lineno}: bare or silent except")
        if isinstance(node, ast.FunctionDef) and node.name.startswith("test_") and not has_check(node):
            problems.append(f"{rel}:{node.lineno}: test without an assertion")
    return problems


def main() -> int:
    problems = []
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file() or path.suffix not in {".py", ".md", ".json", ".toml", ".yml", ".example"}:
            continue
        text = path.read_text(encoding="utf-8")
        if SECRET.search(text):
            problems.append(f"{path.relative_to(ROOT)}: looks like a secret")
        if path.name != "static_guard.py" and HOST_PATH.search(text):
            problems.append(f"{path.relative_to(ROOT)}: local host path")
        if path.suffix == ".py":
            problems += check_python(path, text)
    print("\n".join(problems) or "static guard clean")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
