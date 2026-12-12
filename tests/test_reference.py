import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import support  # noqa: E402


def table_rows(text, heading):
    """Rows of the first Markdown table after a `## heading` line, split into cells."""
    section = text.split("\n## %s\n" % heading, 1)[1].split("\n## ", 1)[0]
    rows = []
    for line in section.split("\n"):
        if line.startswith("| `"):
            rows.append([cell.strip() for cell in line.strip().strip("|").split(" | ")])
    return rows


class ReferenceInSync(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(support.REFERENCE, encoding="utf-8") as fh:
            cls.text = fh.read()
        cls.clinic = support.clinic()

    def test_date(self):
        m = re.search(r"^Reference date: (\d{4}-\d\d-\d\d)$", self.text, re.M)
        self.assertIsNotNone(m)
        self.assertEqual(m.group(1), self.clinic.REFERENCE_DATE)

    def test_limits(self):
        rows = table_rows(self.text, "Limits")
        listed = {row[0].strip("`"): row[1] for row in rows}
        self.assertEqual(listed, self.clinic.LIMITS)

    def test_rules(self):
        rows = table_rows(self.text, "Rules")
        listed = {row[0].strip("`"): row for row in rows}
        self.assertEqual(set(listed), set(self.clinic.RULES))
        for rule_id, row in listed.items():
            rule = self.clinic.RULES[rule_id]
            with self.subTest(rule=rule_id):
                self.assertEqual(row[2], rule.policy)
                self.assertIn("(%s)" % rule.url, row[3])
                self.assertEqual(row[4], "yes" if rule.verified else "no")

    def test_unverified_rules_are_never_high(self):
        clinic = self.clinic
        for rule_id, rule in clinic.RULES.items():
            if not rule.verified:
                finding = clinic.Finding(rule_id, "high", "test")
                self.assertNotEqual(finding.risk, "high", rule_id)

    def test_every_finding_uses_a_known_rule(self):
        script = open(support.SCRIPT, encoding="utf-8").read()
        used = set(re.findall(r"\b((?:IOS|AND|COM)-[A-Z0-9-]+[A-Z0-9])\b", script))
        self.assertEqual(used - set(self.clinic.RULES), set())


if __name__ == "__main__":
    unittest.main()
