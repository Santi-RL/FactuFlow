"""Controles de la excepción de Pillow sin consultar servicios externos."""

import json
import subprocess
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from io import StringIO
from unittest.mock import patch

import python_audit as audit


class PythonAuditTests(unittest.TestCase):
    def setUp(self):
        self.output = StringIO()
        self.enterContext(redirect_stdout(self.output))
        self.enterContext(redirect_stderr(self.output))
        self.latest = self.enterContext(
            patch.object(audit, "latest_pillow", return_value="13.0.0")
        )
        self.deadline = datetime(2027, 1, 22, tzinfo=timezone.utc)
        self.now = self.deadline - timedelta(seconds=1)
        self.issue = {"id": "CVE-2026-137940", "fix_versions": []}
        self.pillow = {"name": "pillow", "version": "13.0.0", "vulns": [self.issue]}
        self.report = {"dependencies": [self.pillow]}

    def test_exception_emits_warning(self):
        self.assertEqual(audit.check(self.report, 1, self.now), 0)
        self.latest.assert_called_once_with()
        self.assertIn("::warning::", self.output.getvalue())
        self.assertIn("CVE-2026-137940", self.output.getvalue())

    def test_clean_upgrade_needs_no_exception(self):
        self.pillow.update(version="13.0.1", vulns=[])
        self.assertEqual(audit.check(self.report, 0, self.deadline), 0)
        self.latest.assert_not_called()

    def test_expiration_is_exclusive(self):
        self.assertEqual(audit.check(self.report, 1, self.deadline), 1)

    def test_new_release_blocks_even_before_advisory_update(self):
        self.latest.return_value = "13.0.1"
        self.assertEqual(audit.check(self.report, 1, self.now), 1)

    def test_fix_blocks_even_before_release_check(self):
        self.issue["fix_versions"] = ["13.0.1"]
        self.assertEqual(audit.check(self.report, 1, self.now), 1)
        self.assertIn("13.0.1", self.output.getvalue())

    def test_wrong_package_version_or_id(self):
        for change in [
            {"name": "other"},
            {"version": "12.0.0"},
            {"version": "13.0.1"},
            {"vulns": [dict(self.issue, id="CVE-OTHER")]},
        ]:
            with self.subTest(change=change):
                report = {"dependencies": [{**self.pillow, **change}]}
                self.assertEqual(audit.check(report, 1, self.now), 1)

    def test_second_finding_blocks(self):
        other = dict(self.issue, id="CVE-OTHER")
        self.pillow["vulns"].append(other)
        self.assertEqual(audit.check(self.report, 1, self.now), 1)
        self.pillow["vulns"].pop()
        self.report["dependencies"].append(
            dict(self.pillow, name="other", vulns=[other])
        )
        self.assertEqual(audit.check(self.report, 1, self.now), 1)

    @patch("python_audit.subprocess.run")
    def test_incomplete_audits_fail_closed(self, run):
        for status, output in [
            (1, b""),
            (0, b"{}"),
            (0, b'{"dependencies": []}'),
            (0, b'{"dependencies": [{"skip_reason":"missing"}]}'),
            (0, b'{"dependencies": [{"vulns":[]}]}'),
            (1, b'{"dependencies": [{"name":"a","version":"1","vulns":[]}]}'),
            (2, json.dumps(self.report)),
            (0, json.dumps(self.report)),
        ]:
            with self.subTest(status=status, output=output):
                run.return_value = subprocess.CompletedProcess([], status, output)
                self.assertEqual(audit.main(), 1)

    @patch("python_audit.subprocess.run")
    def test_pypi_failure_blocks(self, run):
        self.latest.side_effect = TimeoutError()
        run.return_value = subprocess.CompletedProcess([], 1, json.dumps(self.report))
        with patch.object(audit, "datetime") as clock:
            clock.now.return_value = self.now
            self.assertEqual(audit.main(), 1)
        self.latest.assert_called_once_with()
        command = run.call_args.args[0]
        self.assertIn("--strict", command)
        self.assertIn("requirements-dev.txt", command)
        self.assertNotIn("--ignore-vuln", command)
