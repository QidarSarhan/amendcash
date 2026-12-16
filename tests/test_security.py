"""Synthetic filesystem tests for the bounded bundle reader."""

import hashlib
from contextlib import nullcontext, redirect_stderr, redirect_stdout
import importlib.util
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock


SCRIPT = (Path(__file__).resolve().parents[1] / "skills" / "amendcash"
          / "scripts" / "amendcash.py")
SPEC = importlib.util.spec_from_file_location("amendcash", str(SCRIPT))
trace = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(trace)


class BundleReaderTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.bundle = self.root / "fixture"
        self.bundle.mkdir()
        self.case = self.bundle / "case.json"
        self.inputs = {
            "case.json": b"{}",
            "amendment.txt": b"Fictional evidence.\r\n",
            "invoices.csv": b"synthetic,\xff\n",
            "cash-plan.csv": b"synthetic\n",
        }
        for name, data in self.inputs.items():
            (self.bundle / name).write_bytes(data)

    def assert_rejected(self, path, message=None):
        with self.assertRaises(trace.BundleError) as caught:
            trace.read_bundle(path)
        self.assertNotIn(str(self.root), str(caught.exception))
        self.assertNotIn("Fictional evidence.", str(caught.exception))
        if message is not None:
            self.assertEqual(str(caught.exception), message)

    def make_link(self, link, target, directory=False):
        try:
            link.symlink_to(target, target_is_directory=directory)
        except (NotImplementedError, OSError):
            self.skipTest("Symbolic link creation is unavailable.")

    def test_bytes_and_hashes_from_fixed_siblings(self):
        (self.bundle / "unrelated.txt").write_bytes(b"ignore")
        bundle = trace.read_bundle(self.case)
        self.assertEqual(set(bundle), set(self.inputs))
        for name, data in self.inputs.items():
            self.assertEqual(bundle[name].data, data)
            self.assertEqual(bundle[name].sha256, hashlib.sha256(data).hexdigest())

    def test_relative_case_under_working_directory(self):
        with mock.patch.object(trace.Path, "cwd", return_value=self.root):
            self.assertEqual(trace.read_bundle("fixture/case.json")["case.json"].data, b"{}")

    @unittest.skipUnless(os.name == "posix", "Descriptor-relative directory scan")
    def test_scan_stops_at_last_required_name(self):
        def entries():
            for name in self.inputs:
                yield Path(name)
            self.fail("scan continued past the last sibling")

        with mock.patch.object(trace.os, "scandir", return_value=nullcontext(entries())) as scan, \
                mock.patch.object(trace.os, "listdir", side_effect=AssertionError), \
                mock.patch.object(trace, "MAX_DIRECTORY_ENTRIES", len(self.inputs)):
            self.assertEqual(set(trace.read_bundle(self.case)), set(self.inputs))
            self.assertIsInstance(scan.call_args[0][0], int)

    @unittest.skipUnless(os.name == "posix", "Descriptor-relative directory scan")
    def test_scan_limit_returns_private_cli_error(self):
        errors, output = io.StringIO(), io.StringIO()
        with mock.patch.object(trace, "MAX_DIRECTORY_ENTRIES", 3), \
                redirect_stderr(errors), redirect_stdout(output):
            self.assertEqual(trace.main(["trace", str(self.case)]), 2)
        self.assertIn("scan exceeds 3 entries", errors.getvalue())
        self.assertNotIn(str(self.root), errors.getvalue())
        self.assertEqual(output.getvalue(), "")

    @unittest.skipUnless(os.name == "posix", "POSIX change detection")
    def test_changed_or_replaced_earlier_file_invalidates_bundle(self):
        read = trace._read_fd
        for replace in (False, True):
            with self.subTest(replace=replace):
                self.case.write_bytes(b"{}")

                def read_then_change(fd):
                    result = read(fd)
                    if result.data == b"{}":
                        if replace:
                            other = self.root / "replacement"
                            other.write_bytes(b"[]")
                            other.replace(self.case)
                        else:
                            self.case.write_bytes(b"changed")
                    return result

                with mock.patch.object(trace, "_read_fd", side_effect=read_then_change):
                    self.assert_rejected(self.case, "Bundle inputs changed during reading.")

    @unittest.skipUnless(os.name == "nt", "Windows sharing modes")
    def test_windows_denies_changes_to_earlier_inputs(self):
        read = trace._read_fd

        def check_share(fd):
            result = read(fd)
            if result.data == self.inputs["cash-plan.csv"]:
                with self.assertRaises(PermissionError):
                    self.case.write_bytes(b"changed")
            return result

        with mock.patch.object(trace, "_read_fd", side_effect=check_share):
            self.assertEqual(trace.read_bundle(self.case)["case.json"].data, b"{}")

    def test_parent_traversal_is_rejected_before_filesystem_read(self):
        for path in ("fixture/../fixture/case.json", r"fixture\..\fixture\case.json"):
            with self.subTest(path=path):
                self.assert_rejected(path, "Invalid case path.")

    def test_unc_and_device_prefixes_are_rejected(self):
        for path in (r"\\server\share\case.json", "//server/share/case.json",
                     r"\\?\C:\fixture\case.json", r"\\.\C:\fixture\case.json"):
            with self.subTest(path=path):
                self.assert_rejected(path, "Invalid case path.")

    @unittest.skipUnless(os.name == "nt", "Windows path forms")
    def test_windows_drive_relative_stream_and_device_names_are_rejected(self):
        for path in (r"C:fixture\case.json", r"\fixture\case.json",
                     r"C:\fixture:stream\case.json", r"C:\NUL.txt\case.json",
                     r"C:\fixture. \case.json"):
            with self.subTest(path=path):
                self.assert_rejected(path, "Invalid case path.")

    def test_manifest_name_is_fixed(self):
        self.assert_rejected(self.bundle / "other.json",
                             "Select the case manifest by its fixed filename.")

    def test_missing_fixed_sibling(self):
        (self.bundle / "invoices.csv").unlink()
        self.assert_rejected(self.case)

    def test_wrong_case_sibling_name_is_rejected(self):
        source = self.bundle / "invoices.csv"
        data = source.read_bytes()
        source.unlink()
        wrong = self.bundle / "INVOICES.CSV"
        wrong.write_bytes(data)
        if wrong.exists() and not (self.bundle / "invoices.csv").exists():
            # Case-sensitive filesystem: wrong name simply missing.
            self.assert_rejected(self.case)
        else:
            # Case-insensitive filesystem: handle/name case must still match.
            self.assert_rejected(self.case)

    def test_directory_in_place_of_source(self):
        source = self.bundle / "invoices.csv"
        source.unlink()
        source.mkdir()
        self.assert_rejected(self.case)

    def test_manifest_link_is_rejected(self):
        target = self.root / "other.json"
        target.write_bytes(b"{}")
        self.case.unlink()
        self.make_link(self.case, target)
        self.assert_rejected(self.case)

    def test_source_link_to_absolute_target_is_rejected(self):
        source = self.bundle / "amendment.txt"
        target = self.root / "outside.txt"
        target.write_bytes(b"outside")
        source.unlink()
        self.make_link(source, target)
        self.assert_rejected(self.case)

    def test_hard_linked_manifest_and_sources_are_rejected(self):
        for name in self.inputs:
            with self.subTest(name=name):
                alias = self.root / name
                try:
                    os.link(self.bundle / name, alias)
                except (NotImplementedError, OSError):
                    self.skipTest("Hard link creation is unavailable.")
                try:
                    self.assert_rejected(self.case, "Bundle inputs must have exactly one hard link.")
                finally:
                    alias.unlink()

    def test_directory_link_in_ancestor_is_rejected(self):
        alias = self.root / "alias"
        self.make_link(alias, self.root, directory=True)
        self.assert_rejected(alias / "fixture" / "case.json")

    @unittest.skipUnless(hasattr(os, "mkfifo"), "Requires a POSIX FIFO")
    def test_fifo_is_rejected(self):
        source = self.bundle / "amendment.txt"
        source.unlink()
        os.mkfifo(source)
        self.assert_rejected(self.case)

    @unittest.skipUnless(os.name == "posix", "Requires descriptor-relative opens")
    def test_link_swapped_in_after_metadata_check_is_rejected(self):
        source = self.bundle / "amendment.txt"
        target = self.root / "outside.txt"
        target.write_bytes(b"outside")
        probe = self.root / "probe"
        self.make_link(probe, target)
        probe.unlink()
        original_stat = os.stat

        def stat_then_swap(path, *args, **kwargs):
            info = original_stat(path, *args, **kwargs)
            if path == "amendment.txt":
                source.unlink()
                source.symlink_to(target)
            return info

        with mock.patch.object(trace.os, "stat", side_effect=stat_then_swap):
            self.assert_rejected(self.case)
        self.assertTrue(source.is_symlink())

    def test_exact_limit_is_accepted(self):
        data = b"x" * 32
        (self.bundle / "amendment.txt").write_bytes(data)
        with mock.patch.object(trace, "MAX_INPUT_BYTES", len(data)):
            self.assertEqual(trace.read_bundle(self.case)["amendment.txt"].data, data)

    def test_oversized_manifest_and_sources_are_rejected(self):
        for name, original in self.inputs.items():
            with self.subTest(name=name):
                path = self.bundle / name
                path.write_bytes(b"x" * 33)
                try:
                    with mock.patch.object(trace, "MAX_INPUT_BYTES", 32):
                        self.assert_rejected(self.case, "A bundle input exceeds the byte limit.")
                finally:
                    path.write_bytes(original)

    def test_read_is_bounded_when_size_metadata_is_stale(self):
        with (self.root / "empty").open("w+b") as source:
            empty_file_info = os.fstat(source.fileno())
            contents = io.BytesIO(b"x" * 100)
            read = mock.Mock(wraps=contents.read)
            contents.read = read
            with mock.patch.object(trace, "MAX_INPUT_BYTES", 32), \
                    mock.patch.object(trace.os, "fstat", return_value=empty_file_info), \
                    mock.patch.object(trace.os, "fdopen", return_value=contents):
                with self.assertRaisesRegex(trace.BundleError, "exceeds the byte limit"):
                    trace._read_fd(source.fileno())
            read.assert_called_once_with(33)


if __name__ == "__main__":
    unittest.main()
