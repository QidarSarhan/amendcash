"""Exercise the generator in a staged checkout with synthetic release inputs."""

import ast
import hashlib
import json
import os
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SKILL = "skills/amendcash"
AGENT = f"{SKILL}/agents/openai.yaml"
ARCHIVE = "amendcash-v0.1.0.zip"
DEMO = {
    "amendment.txt": b"Fictional amendment\n",
    "case.json": b'{"fixture": "archive membership only"}\n',
    "cash-plan.csv": b"fictional cash plan\n",
    "invoices.csv": b"fictional invoice\n",
}


class BuildTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        for relative in ("tools/build.py", "product.json", "plugin.json", "README.md",
                         "docs/README.ar.md.in", "README.ar.md",
                         "SECURITY.md", f"{SKILL}/SKILL.md", AGENT,
                         f"{SKILL}/references/formats.md", f"{SKILL}/references/limits.md",
                         f"{SKILL}/scripts/amendcash.py"):
            destination = self.root / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / relative, destination)
        (self.root / "LICENSE").write_bytes(b"Synthetic license file for packaging tests\n")
        demo_dir = self.root / SKILL / "examples/demo"
        demo_dir.mkdir(parents=True)
        for name, data in DEMO.items():
            (demo_dir / name).write_bytes(data)
        self.archive = self.root / "dist" / ARCHIVE

    def run_build(self, *args, code=0):
        result = subprocess.run(
            [sys.executable, "-I", "-W", "error", str(self.root / "tools/build.py"), *args],
            cwd=str(self.root / "tools"), capture_output=True, encoding="utf-8", timeout=15,
        )
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        return result

    def test_drift_is_detected_and_generation_preserves_unmanaged_readme(self):
        self.run_build("--check")
        readme = self.root / "README.md"
        original = readme.read_bytes()
        amended = original + b"\nUnmanaged text\n"
        readme.write_bytes(amended.replace(ARCHIVE.encode("ascii"), b"stale.zip"))
        (self.root / "plugin.json").unlink()
        (self.root / AGENT).write_bytes(b"stale\n")
        result = self.run_build("--check", "--dist", code=1)
        for path in ("README.md", "plugin.json", AGENT):
            self.assertIn(path, result.stderr)
        self.assertIn(b"stale.zip", readme.read_bytes())
        self.assertFalse(self.archive.parent.exists())
        self.run_build()
        self.assertEqual(readme.read_bytes(), amended)
        self.run_build("--check")

    def test_arabic_readme_is_generated_checked_and_packaged(self):
        arabic = self.root / "README.ar.md"
        arabic.write_bytes(b"stale")
        self.assertIn("README.ar.md", self.run_build("--check", code=1).stderr)
        self.run_build("--dist")
        expected = (self.root / "docs/README.ar.md.in").read_text(encoding="utf-8")
        self.assertEqual(arabic.read_text(encoding="utf-8"), expected.replace("@ARCHIVE@", ARCHIVE))
        with zipfile.ZipFile(self.archive) as archive:
            self.assertEqual(archive.read("README.ar.md"), arabic.read_bytes())
        self.run_build("--check")

    def test_tag_matches_only_the_skill_version(self):
        self.run_build("--check", "--expect-tag", "v0.1.0")
        for tag in ("0.1.0", "v0.1.1", "../v0.1.0", ""):
            with self.subTest(tag=tag):
                result = self.run_build("--dist", "--expect-tag", tag, code=2)
                self.assertIn("tag does not match", result.stderr)
        self.assertFalse(self.archive.parent.exists())

    def test_archive_bytes_ignore_source_mtime(self):
        self.run_build("--dist")
        first = self.archive.read_bytes()
        os.utime(self.root / "SECURITY.md", (1700000000, 1700000000))
        self.run_build("--check", "--dist")
        self.assertEqual(self.archive.read_bytes(), first)

    def test_checksum_names_and_covers_the_exact_zip(self):
        self.run_build("--dist")
        expected = hashlib.sha256(self.archive.read_bytes()).hexdigest()
        self.assertEqual((self.archive.parent / "SHA256SUMS").read_bytes(),
                         f"{expected}  {ARCHIVE}\n".encode("ascii"))

    def test_release_workflow_matches_archive_members(self):
        build = runpy.run_path(str(ROOT / "tools/build.py"))
        workflow = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
        skill = re.search(r"(?m)^\s*skill = (.+)$", workflow)
        members = re.search(r"expected_members = sorted\((\[.*?\])\)", workflow, re.DOTALL)
        self.assertIsNotNone(skill)
        self.assertIsNotNone(members)
        # Expand the one prefix used in the list without executing workflow code.
        prefix = ast.literal_eval(skill.group(1))
        self.assertEqual(prefix, build["SKILL"])
        entries = members.group(1).replace('f"{skill}/', '"' + prefix + '/')
        self.assertCountEqual(ast.literal_eval(entries), build["ARCHIVE_MEMBERS"])

    def test_archive_members_are_exact(self):
        (self.root / SKILL / "private-case.csv").write_bytes(b"synthetic sentinel")
        self.run_build("--dist")
        with zipfile.ZipFile(self.archive) as archive:
            self.assertEqual(archive.namelist(), sorted([
                "plugin.json", "README.md", "README.ar.md", "LICENSE", "SECURITY.md", f"{SKILL}/SKILL.md",
                AGENT, f"{SKILL}/references/formats.md", f"{SKILL}/references/limits.md",
                f"{SKILL}/scripts/amendcash.py",
                *(f"{SKILL}/examples/demo/{name}" for name in DEMO),
            ]))
            self.assertIsNone(archive.testzip())

    def test_standalone_demo_members_preserve_bytes_and_are_required(self):
        self.run_build("--dist")
        with zipfile.ZipFile(self.archive) as archive:
            for name, data in DEMO.items():
                self.assertEqual(archive.read(f"{SKILL}/examples/demo/{name}"), data)
        (self.root / SKILL / "examples/demo/case.json").unlink()
        self.archive.unlink()
        result = self.run_build("--dist", code=2)
        self.assertIn("examples/demo/case.json", result.stderr)
        self.assertFalse(self.archive.exists())

    def test_manifest_metadata_and_resolvable_archive_references(self):
        self.run_build("--check", "--dist")
        with zipfile.ZipFile(self.archive) as archive:
            plugin = json.loads(archive.read("plugin.json"))
            self.assertEqual(plugin["name"], Path(SKILL).name)
            self.assertEqual(plugin["version"], "0.1.0")
            self.assertEqual(plugin["license"], "Apache-2.0")
            skill = archive.read(f"{SKILL}/SKILL.md").decode("utf-8")
            self.assertIn("description: " + plugin["description"], skill)
            self.assertIn("allow_implicit_invocation: false", archive.read(AGENT).decode("utf-8"))
            for name in ("formats.md", "limits.md"):
                self.assertIn(f"(references/{name})", skill)
                self.assertIn(f"{SKILL}/references/{name}", archive.namelist())

    def test_linked_distribution_directory_is_rejected(self):
        outside_dist = self.root / "other"
        outside_dist.mkdir()
        try:
            self.archive.parent.symlink_to(outside_dist, target_is_directory=True)
        except (NotImplementedError, OSError):
            self.skipTest("directory symlinks unavailable")
        result = self.run_build("--dist", code=2)
        self.assertIn("linked build path: dist", result.stderr)
        self.assertEqual(list(outside_dist.iterdir()), [])

    def test_deeply_nested_product_json_reports_build_error(self):
        (self.root / "product.json").write_text("[" * 200000 + "]" * 200000, encoding="utf-8")
        result = self.run_build("--check", code=2)
        self.assertIn("build:", result.stderr)
        self.assertEqual(result.returncode, 2)
        self.assertNotIn("RecursionError", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    @unittest.skipUnless(hasattr(os, "symlink"), "symlinks unavailable")
    def test_symlinked_release_source_is_rejected(self):
        outside = self.root / "outside.txt"
        outside.write_text("outside\n", encoding="utf-8")
        target = self.root / "README.md"
        try:
            target.unlink()
            os.symlink(outside, target)
        except (NotImplementedError, OSError):
            self.skipTest("file symlinks unavailable")
        result = self.run_build("--check", code=2)
        self.assertIn("linked build path: README.md", result.stderr)

    def test_oversized_release_source_fails_before_publishing(self):
        source = self.root / SKILL / "examples/demo/amendment.txt"
        source.write_bytes(b"x" * (5 * 1024 * 1024 + 1))
        result = self.run_build("--dist", code=2)
        self.assertEqual(result.stderr, "build: build file exceeds the 5 MiB size limit\n")
        self.assertFalse(self.archive.parent.exists())

    def test_oversized_existing_zip_is_left_in_place(self):
        self.archive.parent.mkdir()
        with self.archive.open("wb") as archive:
            archive.truncate(128 * 1024 * 1024 + 1)
        result = self.run_build("--dist", code=2)
        self.assertEqual(result.stderr, "build: build file exceeds the 128 MiB size limit\n")
        self.assertEqual(self.archive.stat().st_size, 128 * 1024 * 1024 + 1)
        self.assertFalse((self.archive.parent / "SHA256SUMS").exists())

    def test_stages_checksum_before_replacing_zip(self):
        watcher = self.root / "watch_dist.py"
        watcher.write_text(
            "import hashlib, runpy, sys\n"
            "from pathlib import Path\n"
            "replace = Path.replace\n"
            "def check(self, target):\n"
            "    if target.suffix == '.zip':\n"
            "        digest = hashlib.sha256(self.read_bytes()).hexdigest()\n"
            "        expected = f'{digest}  {target.name}\\n'.encode('ascii')\n"
            "        assert any(p.read_bytes() == expected for p in self.parent.iterdir()\n"
            "                   if p != self and p != target and p.name != 'SHA256SUMS')\n"
            "    return replace(self, target)\n"
            "Path.replace = check\n"
            "sys.argv = ['build.py', '--dist']\n"
            f"runpy.run_path({str(self.root / 'tools/build.py')!r}, run_name='__main__')\n",
            encoding="utf-8",
        )
        result = subprocess.run([sys.executable, "-I", str(watcher)], cwd=str(self.root / "tools"),
                                capture_output=True, encoding="utf-8", timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(self.archive.is_file())

    def test_failed_checksum_write_restores_previous_release_pair(self):
        self.run_build("--dist")
        first_zip = self.archive.read_bytes()
        first_sums = (self.root / "dist/SHA256SUMS").read_bytes()
        (self.root / "LICENSE").write_bytes(b"Changed synthetic license\n")

        failer = self.root / "fail_dist.py"
        failer.write_text(
            "import runpy, sys, zipfile\n"
            "from pathlib import Path\n"
            "replace = Path.replace\n"
            "def fail_checksum(self, target):\n"
            "    if target.name == 'SHA256SUMS':\n"
            f"        with zipfile.ZipFile(target.with_name({ARCHIVE!r})) as archive:\n"
            "            assert archive.read('LICENSE') == b'Changed synthetic license\\n'\n"
            "        raise OSError('locked')\n"
            "    return replace(self, target)\n"
            "Path.replace = fail_checksum\n"
            "sys.argv = ['build.py', '--dist']\n"
            f"runpy.run_path({str(self.root / 'tools/build.py')!r}, run_name='__main__')\n",
            encoding="utf-8",
        )
        result = subprocess.run([sys.executable, "-I", str(failer)], cwd=str(self.root / "tools"),
                                capture_output=True, encoding="utf-8", timeout=15)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertEqual((self.root / "dist" / ARCHIVE).read_bytes(), first_zip)
        self.assertEqual((self.root / "dist/SHA256SUMS").read_bytes(), first_sums)
        self.assertEqual({path.name for path in self.archive.parent.iterdir()}, {ARCHIVE, "SHA256SUMS"})
