"""The processed Acts contain the law itself, not page footnotes."""
import re
import unittest

from ingestion.parser import ACTS, parse_act
from retrieval.statutes import load_sections


class ParserTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.parsed = {a["prefix"]: parse_act(a) for a in ACTS}
        cls.records = {r["id"]: r for recs, _ in cls.parsed.values() for r in recs}

    def test_every_listed_section_is_found(self):
        for prefix, (_, problems) in self.parsed.items():
            self.assertFalse([p for p in problems if "NOT FOUND" in p], prefix)

    def test_no_section_starts_with_a_footnote(self):
        for r in self.records.values():
            self.assertNotRegex(r["text"], r"^\d+\.\s*(Ins|Subs?)\.", r["id"])

    def test_sections_that_used_to_be_wrong(self):
        expected = {"COMP2002_S004": "No enterprise or group shall abuse its dominant position",
                    "COMP2002_S005": "shall be a combination",
                    "COMP2002_S006": "No person or enterprise shall enter into a combination",
                    "COMP2002_S006A": "Open offers",
                    "ITA2000_S003": "Authentication of electronic records",
                    "ITA2000_S004": "Where any law provides",
                    "ITA2000_S070": "Critical Information Infrastructure",
                    "ITA2000_S070A": "national nodal agency"}
        for i, phrase in expected.items():
            self.assertIn(phrase, re.sub(r"\s+", " ", self.records[i]["text"]), i)

    def test_section_66a_is_marked_omitted_with_its_note(self):
        r = self.records["ITA2000_S066A"]
        self.assertEqual(r["status"], "omitted")
        self.assertIn("Shreya Singhal", " ".join(r["amendment_notes"]))

    def test_saved_files_match_the_parser(self):
        self.assertEqual(load_sections(), self.records)


if __name__ == "__main__":
    unittest.main()
