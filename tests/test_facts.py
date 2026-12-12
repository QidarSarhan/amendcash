"""Check quick-start commands and the wording of documented expectations."""

import re
import unittest

from test_inputs import SCRIPT


ROOT = SCRIPT.parents[3]


class DocumentationFactsTests(unittest.TestCase):
    def setUp(self):
        self.readme = (ROOT / "README.md").read_text(encoding="utf-8")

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
