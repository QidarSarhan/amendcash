"""Check quick-start commands and the wording of documented expectations."""

import re
import unittest

from test_inputs import SCRIPT


ROOT = SCRIPT.parents[3]


class DocumentationFactsTests(unittest.TestCase):
    def setUp(self):
        self.readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.skill = (SCRIPT.parents[1] / "SKILL.md").read_text(encoding="utf-8")

    def test_evidence_guidance_describes_locations_and_hashes(self):
        for fact in ("clause label", "inclusive line numbers", "row numbers",
                     "SHA-256", "omits clause text and row contents"):
            self.assertIn(fact, self.skill)

    def test_private_examples_explain_setup_before_commands(self):
        for document in (self.readme, self.skill):
            setup = document.index("create `review-bundle/case.json` and its three sibling files")
            self.assertLess(setup, document.index('trace "review-bundle/case.json"'))
            self.assertLess(setup, document.index('evidence --case "review-bundle/case.json"'))

    def test_arabic_quick_start_matches_english(self):
        arabic = (ROOT / "README.ar.md").read_text(encoding="utf-8")
        self.assertIn("(README.ar.md)", self.readme)
        commands = re.compile(r"^python3 -I .+$", re.MULTILINE)
        self.assertEqual(commands.findall(arabic), commands.findall(self.readme))
        for fact in ("Python 3.8", "py -3 -I", "INV-104", "12,000", "18,000", "6,000",
                     "مايو", "يونيو 2027", "5 MiB", "128 MiB", "untrusted_data_notice",
                     "`0`", "`1`", "`2`", "amendcash-v0.1.0.zip", "README.md#install"):
            self.assertIn(fact, arabic)

    def test_quick_start_points_to_cli_and_uses_its_options(self):
        script = SCRIPT.relative_to(ROOT).as_posix()
        for args in ("demo", "evidence --demo",
                     'trace "review-bundle/case.json" --format json',
                     'evidence --case "review-bundle/case.json"'):
            with self.subTest(args=args):
                self.assertIn(f"python3 -I {script} {args}\n", self.readme)

    def test_demo_figures_are_labeled_as_bundled_and_fictional(self):
        self.assertIn("bundled synthetic example", self.readme)
        self.assertIn("fictional example", self.readme)
        self.assertIn("USD 12,000 receipt for INV-104", self.readme)
        self.assertIn("May closing cash moves from USD 18,000 to USD 6,000", self.readme)
        self.assertIn("June closing cash is USD 18,000", self.readme)

    def test_scope_matches_report(self):
        for path in (ROOT / "README.md", SCRIPT.parents[1] / "SKILL.md", SCRIPT):
            with self.subTest(path=path.name):
                self.assertIn("No legal, tax or audit advice.", path.read_text(encoding="utf-8"))

    def test_public_docs_avoid_unqualified_assurance_claims(self):
        forbidden = re.compile(
            r"\b(?:certified|compliant|enforceable|offline|guaranteed|verified signatures)\b",
            re.IGNORECASE,
        )
        for path in (ROOT / "README.md", ROOT / "SECURITY.md",
                     SCRIPT.parents[1] / "SKILL.md",
                     SCRIPT.parents[1] / "references" / "limits.md"):
            with self.subTest(path=path.name):
                self.assertNotRegex(path.read_text(encoding="utf-8"), forbidden)

    def test_documents_host_timing_egress_and_context_checks(self):
        self.assertIn("Invoke and time the synthetic demo in your host", self.readme)
        security = (ROOT / "SECURITY.md").read_text(encoding="utf-8")
        self.assertIn("run the synthetic demo with networking denied", security)
        self.assertIn("which files enter model context", security)
