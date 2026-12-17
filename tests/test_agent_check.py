"""Scope guard regressions; no writes to the checkout or runtime data."""

import json
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import agent_check as guard

BASE = "a" * 40
HEAD = "b" * 40
BLOB = "c" * 40
ORDER = {
    "task": "T-test", "goal": "Check change scope.", "allow": ["tests/check.py"],
    "base": BASE, "checks": ["scope", "synthetic"],
}


def encoded(**fields: object) -> bytes:
    return json.dumps({**ORDER, **fields}).encode()


class ScopeTests(unittest.TestCase):
    def simulate(self, diff: bytes) -> dict[str, object]:
        outputs = [BLOB.encode(), HEAD.encode(), b"commit", b"", diff]
        with (
            patch.object(Path, "read_bytes", return_value=encoded()),
            patch.object(guard, "git", side_effect=outputs) as git,
        ):
            report = guard.run(Path("order.json"), BASE, BLOB)
            git.assert_any_call("merge-base", "--is-ancestor", BASE, HEAD)
            git.assert_called_with("diff", "--name-only", "-z", "--no-renames", BASE, HEAD, "--")
            return report

    def test_allowed(self) -> None:
        self.assertTrue(self.simulate(b"tests/check.py\0")["scope_ok"])

    def test_rename_checks_both_ends(self) -> None:
        report = self.simulate(b"tests/check.py\0tests/old.py\0")
        self.assertFalse(report["scope_ok"])
        self.assertEqual(report["rejected"], ["tests/old.py"])

    def test_protected_deletion_and_unusual_name(self) -> None:
        report = self.simulate(b"config.yaml\0tests/check.py\nother\0")
        self.assertEqual(report["rejected"], ["config.yaml", "tests/check.py\nother"])

    def test_empty_or_malformed_diff(self) -> None:
        for raw in (b"", b"tests/check.py"):
            with self.assertRaises(ValueError):
                self.simulate(raw)

    def test_missing_or_unrelated_base(self) -> None:
        failure = subprocess.CalledProcessError(1, ["git"])
        for outputs in ([failure], [b"commit", failure]):
            with (
                patch.object(guard, "git", side_effect=outputs),
                self.assertRaises(subprocess.CalledProcessError),
            ):
                guard.changed_paths(BASE, HEAD)

    def test_full_ids_and_digest_required(self) -> None:
        with self.assertRaises(ValueError):
            guard.read_order(encoded(), "HEAD", BLOB)
        with (
            patch.object(guard, "git", return_value=b"unexpected"),
            self.assertRaises(ValueError),
        ):
            guard.read_order(encoded(), BASE, BLOB)

    def test_no_scope_expansion_by_manifest(self) -> None:
        invalid = [
            encoded(base=HEAD), encoded(allow=[]), encoded(allow=["x", "x"]),
            encoded(checks=["scope"]), encoded(command="anything"), b"{}",
            b'{"task":"x","task":"y"}', b"not-json",
        ]
        for path in (
            "tests/*.py", "../x", "/tmp/x", "docs/.env.local", "src/utils/prompts.py",
            "src/utils/trial_registry.py", "src/grading/grade_evaluator.py", "config.yaml",
            "data/raw/file", "file.PDF", "model.pt", "poetry.lock",
        ):
            invalid.append(encoded(allow=[path]))
        with patch.object(guard, "git", return_value=BLOB.encode()):
            for raw in invalid:
                with self.subTest(raw=raw), self.assertRaises(ValueError):
                    guard.read_order(raw, BASE, BLOB)
