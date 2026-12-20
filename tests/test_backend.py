"""The web API, with the research step faked: no API calls."""
import json
import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from groq import RateLimitError

import backend


class BackendTest(unittest.TestCase):
    def setUp(self):
        patcher = patch("backend.prepare_search")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = TestClient(backend.app)

    def ask(self, **research):
        with patch("backend.agents.research", **research):
            res = self.client.post("/api/ask", json={"qn": "identity theft?"})
        return [json.loads(line) for line in res.text.splitlines()]

    def test_page_and_assets_load(self):
        for path in ("/", "/static/app.js", "/static/styles.css"):
            self.assertEqual(self.client.get(path).status_code, 200, path)

    def test_acts_list_every_section(self):
        acts = self.client.get("/api/acts").json()
        self.assertEqual(len(acts), 3)
        self.assertEqual(sum(len(a["sections"]) for a in acts), len(backend.load_sections()))

    def test_section_text_and_unknown_section(self):
        r = self.client.get("/api/sections/ITA2000_S066C").json()
        self.assertEqual(r["label"], "Section 66C")
        self.assertIn("three years", r["text"])
        self.assertEqual(self.client.get("/api/sections/NOPE").status_code, 404)

    def test_steps_are_streamed_in_order(self):
        steps = [{"type": "sections", "ids": []}, {"type": "answer", "status": "verified"}]
        self.assertEqual(self.ask(return_value=iter(steps)), steps)

    def test_a_usage_limit_is_named(self):
        error = RateLimitError("org_secret", response=httpx.Response(429, request=httpx.Request("POST", "http://x")), body=None)
        self.assertEqual(self.ask(side_effect=error), [{"type": "error", "reason": "limit"}])

    def test_errors_do_not_leak_details(self):
        self.assertEqual(self.ask(side_effect=RuntimeError("secret key")), [{"type": "error"}])

    def test_blank_and_oversized_questions_are_refused(self):
        for qn in ("", "   ", "x" * 1001):
            self.assertEqual(self.client.post("/api/ask", json={"qn": qn}).status_code, 422)


if __name__ == "__main__":
    unittest.main()
