"""Check a committed Git diff against an exact, reviewed work order (stdlib only)."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path

PROTECTED_DIRS = {"data", "holdout", "verification", "src_00", ".git", "models", "weights"}
PROTECTED_NAMES = {
    "config.yaml", "config.yml", "poetry.lock", "grade_evaluator.py",
    "prompts.py", "trial_registry.py", "secrets.toml",
}
PROTECTED_SUFFIXES = (
    ".pdf", ".sqlite", ".sqlite3", ".db", ".pt", ".pth", ".safetensors", ".pem", ".key",
)


def git(*args: str, data: bytes | None = None) -> bytes:
    return subprocess.run(
        ["git", *args], input=data, capture_output=True, check=True, timeout=30
    ).stdout


def permitted(path: str) -> bool:
    parts = path.casefold().split("/")
    return (
        all(re.fullmatch(r"[a-z0-9._-]+", part) and part not in {".", ".."} for part in parts)
        and not PROTECTED_DIRS.intersection(parts)
        and not any(part.startswith(".env") for part in parts)
        and parts[-1] not in PROTECTED_NAMES
        and not parts[-1].endswith(PROTECTED_SUFFIXES)
    )


def unique_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate JSON key")
    return result


def read_order(raw: bytes, base: str, blob: str) -> tuple[str, set[str]]:
    if not all(re.fullmatch("[0-9a-f]{40}", value) for value in (base, blob)):
        raise ValueError("expected full base commit and order blob IDs")
    if git("hash-object", "--stdin", data=raw).decode().strip() != blob:
        raise ValueError("order differs from reviewed blob")
    order = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_keys)
    if not isinstance(order, dict) or set(order) != {"task", "goal", "allow", "base", "checks"}:
        raise ValueError("invalid work order fields")
    if order["base"] != base or order["checks"] != ["scope", "synthetic"]:
        raise ValueError("base or required checks differ from the expected contract")
    for key in ("task", "goal"):
        if not isinstance(order[key], str) or not order[key].strip():
            raise ValueError(f"missing {key}")
    paths = order["allow"]
    if not isinstance(paths, list) or not paths:
        raise ValueError("empty or invalid path list")
    if any(not isinstance(path, str) or not permitted(path) for path in paths):
        raise ValueError("invalid or protected path in work order")
    if len(set(paths)) != len(paths):
        raise ValueError("duplicate path")
    return order["task"], set(paths)


def changed_paths(base: str, head: str) -> list[str]:
    if git("cat-file", "-t", base).strip() != b"commit":
        raise ValueError("base is not a commit")
    git("merge-base", "--is-ancestor", base, head)
    raw = git("diff", "--name-only", "-z", "--no-renames", base, head, "--")
    if not raw or not raw.endswith(b"\0"):
        raise ValueError("empty or malformed committed diff")
    return sorted(raw[:-1].decode("utf-8").split("\0"))


def run(order_file: Path, base: str, blob: str) -> dict[str, object]:
    task, allowed = read_order(order_file.read_bytes(), base, blob)
    head = git("rev-parse", "--verify", "HEAD").decode().strip()
    changed = changed_paths(base, head)
    rejected = [path for path in changed if path not in allowed or not permitted(path)]
    return {
        "task": task, "base": base, "head": head, "order_blob": blob,
        "changed": changed, "rejected": rejected, "scope_ok": not rejected,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("order", type=Path)
    parser.add_argument("--base", required=True)
    parser.add_argument("--order-blob", required=True)
    args = parser.parse_args()
    try:
        result = run(args.order, args.base, args.order_blob)
    except (ValueError, OSError, subprocess.SubprocessError, RecursionError) as error:
        print(json.dumps({"scope_ok": False, "error": str(error)}, sort_keys=True))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0 if result["scope_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
