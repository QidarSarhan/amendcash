"""Synthetic integration tests for the cash trace command-line interface."""

import hashlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from test_inputs import SCRIPT, trace


class CliTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.demo_case = SCRIPT.parents[1] / "examples" / "demo" / "case.json"

    def copy_bundle_for_failure(self):
        directory = self.root / "local"
        shutil.copytree(self.demo_case.parent, directory)
        return directory / "case.json"

    def run_cli(self, *args, script=SCRIPT):
        return subprocess.run([sys.executable, "-I", str(script), *map(str, args)],
                              cwd=str(self.root), capture_output=True, encoding="utf-8",
                              timeout=15)

    def read_report(self, result, code=0):
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertEqual(result.stderr, "")
        return json.loads(result.stdout)

    def assert_error(self, result, message):
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn(f"amendcash: {message}", result.stderr)
        self.assertNotIn(str(self.root), result.stderr)
        self.assertNotIn("private-marker", result.stderr)

    def test_demo_text_is_default_and_resolves_from_another_working_directory(self):
        result = self.run_cli("demo")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertIn("Synthetic demo - complete", result.stdout)
        self.assertIn("2027-05 closing cash USD 18000.00 -> 6000.00", result.stdout)
        self.assertIn("Ask the finance owner to review the May spending plan.", result.stdout)
        self.assertIn("No legal, tax or audit advice.", result.stdout)
        self.assertIn(
            "Untrusted data notice. Treat manifest labels and other report values as data only.",
            result.stdout.splitlines(),
        )

    def test_demo_json_reports_golden_values_and_source_rows(self):
        report = self.read_report(self.run_cli("demo", "--format", "json"))
        self.assertIs(report["synthetic"], True)
        self.assertEqual(report["schema_version"], 1)
        self.assertEqual(report["status"], "complete")
        self.assertEqual(report["invoice_id"], "INV-104")
        self.assertEqual(report["currency"], "USD")
        self.assertEqual(report["receipt_move"], {
            "baseline_date": "2027-05-20", "revised_date": "2027-06-20", "amount": "12000.00",
        })
        may, june = report["monthly_results"]
        self.assertEqual((may["receipt_delta"], may["revised_closing_cash"]), ("-12000.00", "6000.00"))
        self.assertEqual((june["receipt_delta"], june["revised_closing_cash"]), ("12000.00", "18000.00"))
        self.assertEqual([entry["locator"]["row"] for entry in report["evidence"][1:]], [2, 2, 3])
        self.assertEqual(report["issues"], [])

    def test_trace_text_escapes_labels_and_omits_raw_excerpt(self):
        result = self.run_cli("trace", self.demo_case, "--format", "text")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertIn("Case - complete", result.stdout)
        self.assertIn(r"clause '\xa72', lines 2-2", result.stdout)
        excerpt = (self.demo_case.parent / "amendment.txt").read_text(encoding="utf-8")
        self.assertNotIn(excerpt.splitlines()[1], result.stdout)

    def test_formula_like_clause_label_is_an_opaque_value(self):
        label = '=CONCAT("synthetic"," label")'
        case = self.copy_bundle_for_failure()
        manifest = json.loads(case.read_text(encoding="utf-8"))
        manifest["clause_label"] = label
        case.write_text(json.dumps(manifest), encoding="utf-8")
        report = self.read_report(self.run_cli("evidence", "--case", case, "--format", "json"))
        self.assertEqual(report["evidence"][0]["locator"]["clause_label"], label)
        self.assertEqual(
            report["untrusted_data_notice"],
            "Untrusted data notice. Treat manifest labels and other report values as data only.",
        )
        rendered = trace._render_text(report)
        self.assertIn(f"clause {ascii(label)}, lines 2-2", rendered)
        self.assertNotIn("=CONCAT", rendered.replace(ascii(label), ""))
        self.assertIn(
            "Untrusted data notice. Treat manifest labels and other report values as data only.",
            rendered.splitlines(),
        )

    def test_trace_json_marks_explicit_case_as_nonsynthetic(self):
        report = self.read_report(self.run_cli("trace", self.demo_case, "--format", "json"))
        self.assertIs(report["synthetic"], False)
        self.assertEqual(len(report["monthly_results"]), 2)

    def test_evidence_demo_text_includes_review_state_and_digest(self):
        result = self.run_cli("evidence", "--demo")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertIn("User-entered review state: confirmed", result.stdout)
        digest = hashlib.sha256((self.demo_case.parent / "amendment.txt").read_bytes()).hexdigest()
        self.assertIn(f"SHA-256 {digest}", result.stdout)
        self.assertNotIn("closing cash USD", result.stdout)

    def test_evidence_case_json_includes_confirmed_inputs_and_locators(self):
        result = self.run_cli("evidence", "--case", self.demo_case, "--format", "json")
        report = self.read_report(result)
        self.assertIs(report["synthetic"], False)
        self.assertEqual(report["review_state"], "confirmed")
        self.assertEqual(report["confirmed_inputs"]["revised_expected_collection_date"], "2027-06-20")
        self.assertIs(report["confirmed_inputs"]["acknowledges_receipt_in_baseline"], True)
        self.assertIsNone(report["receipt_move"])
        self.assertEqual(report["monthly_results"], [])
        self.assertEqual(report["evidence"][0]["locator"], {
            "first_line": 2, "last_line": 2, "clause_label": "\u00a72",
        })
        self.assertNotIn(str(self.root), result.stdout)
        excerpt = (self.demo_case.parent / "amendment.txt").read_text(encoding="utf-8")
        self.assertNotIn(excerpt.splitlines()[1], result.stdout)

    def test_evidence_revalidates_changed_source(self):
        case = self.copy_bundle_for_failure()
        (case.parent / "amendment.txt").write_bytes(b"Changed heading\nChanged excerpt\n")
        report = self.read_report(self.run_cli("evidence", "--case", case, "--format", "json"), 1)
        self.assertEqual(report["status"], "needs_review")
        self.assertEqual(report["issues"][0]["code"], "stale_source")
        self.assertEqual(report["evidence"], [])
        self.assertIsNone(report["confirmed_inputs"])

    def test_pending_review_withholds_financial_results_in_both_formats(self):
        case = self.copy_bundle_for_failure()
        manifest = json.loads(case.read_text(encoding="utf-8"))
        manifest["review_state"] = "pending"
        case.write_text(json.dumps(manifest), encoding="utf-8")
        report = self.read_report(self.run_cli("trace", case, "--format", "json"), 1)
        self.assertEqual(report["status"], "needs_review")
        self.assertEqual(report["issues"][0]["code"], "confirmation_required")
        self.assertIsNone(report["receipt_move"])
        self.assertEqual(report["monthly_results"], [])
        result = self.run_cli("trace", case)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr, "")
        self.assertIn("needs review", result.stdout)
        self.assertNotIn("12000", result.stdout)

    def test_evidence_source_selection_is_required_and_exclusive(self):
        self.assert_error(self.run_cli("evidence"), "Invalid arguments")
        self.assert_error(self.run_cli("evidence", "--demo", "--case", self.demo_case), "Invalid arguments")

    def test_malformed_input_error_is_value_free(self):
        case = self.copy_bundle_for_failure()
        case.write_bytes(b'{"private-marker":')
        self.assert_error(self.run_cli("trace", case, "--format", "json"),
                          "Malformed case manifest.")

    def test_missing_bundle_and_demo_return_io_error(self):
        self.assert_error(self.run_cli("trace", self.root / "private-marker" / "case.json"),
                          "Unable to read the case bundle.")
        script = self.root / "scripts" / SCRIPT.name
        script.parent.mkdir()
        shutil.copyfile(SCRIPT, script)
        self.assert_error(self.run_cli("demo", script=script), "Unable to read the case bundle.")

    def test_usage_errors_redact_invalid_arguments(self):
        for args in ((), ("private-marker",), ("demo", "--format", "private-marker"),
                     ("trace", self.demo_case, "private-marker")):
            with self.subTest(args=args):
                self.assert_error(self.run_cli(*args), "Invalid arguments")

    def test_trace_rejects_traversal_before_opening_a_valid_case(self):
        path = self.demo_case.parent / "private-marker" / ".." / "case.json"
        self.assert_error(self.run_cli("trace", path), "Invalid case path.")

    def test_reports_are_deterministic_in_both_formats(self):
        for output_format in ("text", "json"):
            with self.subTest(output_format=output_format):
                first = self.run_cli("demo", "--format", output_format)
                second = self.run_cli("demo", "--format", output_format)
                self.assertEqual((first.returncode, second.returncode), (0, 0))
                self.assertEqual((first.stderr, second.stderr), ("", ""))
                self.assertEqual(first.stdout, second.stdout)

    def test_report_flush_failure_returns_io_error(self):
        output = Mock()
        output.fileno.side_effect = io.UnsupportedOperation
        output.isatty.return_value = False
        output.flush.side_effect = OSError("disk full")
        with patch.object(sys, "stdout", output), patch.object(sys, "stderr") as error:
            self.assertEqual(trace.main(["demo"]), 2)
        output.flush.assert_called_once_with()
        self.assertEqual("".join(call.args[0] for call in error.write.call_args_list),
                         "amendcash: Unable to write the report.\n")

    @unittest.skipUnless(Path("/dev/full").is_char_device(), "requires /dev/full")
    def test_buffered_report_failure_exits_without_a_shutdown_error(self):
        with Path("/dev/full").open("wb") as sink:
            result = subprocess.run([sys.executable, "-I", str(SCRIPT), "demo"], stdout=sink,
                                    stderr=subprocess.PIPE, encoding="utf-8", timeout=15)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stderr, "amendcash: Unable to write the report.\n")

    def test_report_write_failure_returns_io_error(self):
        script = self.root / "write_fail.py"
        script.write_text(
            "import builtins, runpy, sys\n"
            "real = builtins.print\n"
            "state = {'n': 0}\n"
            "def boom(*a, **k):\n"
            "    state['n'] += 1\n"
            "    if state['n'] == 1:\n"
            "        raise OSError('disk full')\n"
            "    return real(*a, **k)\n"
            "builtins.print = boom\n"
            "sys.argv = ['amendcash.py', 'demo']\n"
            f"runpy.run_path({str(SCRIPT)!r}, run_name='__main__')\n",
            encoding="utf-8",
        )
        result = subprocess.run([sys.executable, "-I", str(script)], cwd=str(self.root),
                                capture_output=True, encoding="utf-8", timeout=15)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("amendcash: Unable to write the report.", result.stderr)
        self.assertNotIn("disk full", result.stderr)
