"""Static checks for the standalone skill and its invocation policy."""

import re
import unittest

from test_inputs import SCRIPT


SKILL_DIR = SCRIPT.parents[1]


class SkillFrontmatterTests(unittest.TestCase):
    def setUp(self):
        self.skill = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(self.skill.startswith("---\n"))
        self.frontmatter, self.workflow = self.skill[4:].split("\n---\n", 1)

    def test_skill_name_matches_directory(self):
        self.assertIn("name: " + SKILL_DIR.name, self.frontmatter.splitlines())

    def test_skill_metadata_declares_license_and_version(self):
        self.assertIn("license: Apache-2.0", self.frontmatter.splitlines())
        self.assertRegex(self.frontmatter, r'(?m)^metadata:\n  version: "0\.1\.0"$')

    def test_description_names_the_workflow(self):
        description = re.search(r"(?m)^description: (.+)$", self.frontmatter)
        self.assertIsNotNone(description)
        self.assertIn("one open invoice", description.group(1))

    def test_invocation_is_explicit(self):
        config = (SKILL_DIR / "agents" / "openai.yaml").read_text(encoding="utf-8")
        self.assertRegex(config, r"(?m)^policy:\n  allow_implicit_invocation: false$")
        self.assertIn("explicitly invokes `$amendcash`", self.workflow)
        self.assertIn("Never open, search, preview", self.workflow)

    def test_workflow_links_stay_inside_standalone_skill(self):
        links = re.findall(r"\]\(([^)]+)\)", self.workflow)
        self.assertEqual(set(links), {"references/formats.md", "references/limits.md"})
        for link in links:
            self.assertTrue((SKILL_DIR / link).is_file(), link)
        self.assertTrue(SCRIPT.is_file())
