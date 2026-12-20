"""Indian Kanoon lookups against a fake server: no network, no cost."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

import agents
from retrieval import kanoon
from verifier import ClaimCheck, Verdict

DOCS = {
    1: ("Section 302 in The Indian Penal Code, 1860", "Union of India - Section",
        "<p>Whoever commits murder shall be punished with death, or imprisonment for life.</p>"),
    2: ("Section 66C in The Information Technology Act, 2000", "Union of India - Section", "<p>x</p>"),
    4: ("The Railways Act, 1989", "Union of India - Act", "<p>murder punishment</p>"),
    5: ("Rajasthan Excise Act, 1950", "State of Rajasthan - Act", "<p>No licensee shall sell liquor to a person "
        "under the age of 18 years.</p>"),
    3: ("Bachan Singh vs State Of Punjab on 9 May, 1980", "Supreme Court of India",
        "<p>The death penalty is for the rarest of rare cases.</p><script>bad()</script>"),
}


class Server:
    def __init__(self, status=200):
        self.status, self.calls = status, []

    def __call__(self, request):
        self.calls.append(request)
        if self.status != 200:
            return httpx.Response(self.status, json={"detail": "no"})
        if request.url.path == "/search/":
            query = request.url.params["formInput"]
            tids = (4, 5) if "excise" in query else (2, 4, 1) if "doctypes: laws" in query else (3,)
            return httpx.Response(200, json={"docs": [
                {"tid": t, "title": DOCS[t][0], "docsource": DOCS[t][1]} for t in tids]})
        title, court, doc = DOCS[int(request.url.path.split("/")[2])]
        return httpx.Response(200, json={"title": title, "docsource": court, "doc": doc, "publishdate": "1980-05-09"})


class Model:
    """Returns search terms, one draft, then a passing check."""
    draft = "Murder is punishable with death or life imprisonment [IK_1]."

    def __init__(self, provisions=()):
        self.prompts, self.provisions = [], list(provisions)

    def invoke(self, messages):
        self.prompts.append(messages)
        return AIMessage(self.draft)

    def with_structured_output(self, schema):
        if schema is kanoon.SearchTerms:
            return RunnableLambda(lambda _: kanoon.SearchTerms(
                provisions=self.provisions, laws="murder punishment", rulings="murder death"))
        return RunnableLambda(lambda _: Verdict(claims=[
            ClaimCheck(claim="c", supported=True, evidence_id="IK_1")]))


class KanoonTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.settings = {"INDIANKANOON_API_KEY": "test-key"}
        for p in (patch.object(kanoon, "STORE", Path(folder.name)),
                  patch.object(kanoon, "_setting", lambda name: self.settings.get(name, ""))):
            p.start()
            self.addCleanup(p.stop)

    def session(self, server):
        return kanoon.Session(httpx.Client(transport=httpx.MockTransport(server)))

    def lookup(self, server):
        return kanoon.lookup("punishment for murder?", Model(), self.session(server))

    def test_finds_laws_and_rulings_and_counts_the_cost(self):
        server = Server()
        records, notice = self.lookup(server)
        self.assertEqual([(r["id"], r["kind"]) for r in records], [("IK_1", "law"), ("IK_3", "ruling")])
        self.assertEqual(notice, "")
        self.assertIn("Bharatiya Nyaya Sanhita", records[0]["note"])
        self.assertNotIn("bad()", records[1]["text"])
        self.assertEqual(kanoon.status()["left"], 400 - 1.40)      # 2 searches, 2 documents

    def test_named_section_is_found_by_title(self):
        server = Server()
        model = Model([kanoon.Provision(act="Indian Penal Code", number="302"),
                       kanoon.Provision(act="Information Technology Act", number="66C")])
        records, _ = kanoon.lookup("murder?", model, self.session(server))
        self.assertEqual([r["id"] for r in records], ["IK_1", "IK_3"])
        self.assertEqual(server.calls[0].url.params["formInput"],
                         "title: 103 Bharatiya Nyaya Sanhita doctypes: laws")
        self.assertEqual(len(server.calls), 5)      # nothing paid for the Act stored locally

    def test_old_numbers_under_new_laws_are_not_trusted(self):
        guess = [kanoon.Provision(act="Bharatiya Nyaya Sanhita", number="302")]
        self.assertEqual(kanoon.provisions_to_find(guess, "punishment for murder?"), [])
        self.assertEqual(len(kanoon.provisions_to_find(guess, "What is section 302 of the BNS?")), 1)
        guess = [kanoon.Provision(act="Motor Vehicles Act", number="124")]
        self.assertEqual(kanoon.provisions_to_find(guess, "fine for no helmet?"), [])

    def test_state_law_uses_whole_acts_whose_title_fits(self):
        for state, notice in (("", kanoon.STATE_NOTICE), ("Rajasthan", "")):
            terms = kanoon.SearchTerms(laws="age liquor sell", rulings="", act_title="excise",
                                       state_law=True, state=state)
            with patch.object(kanoon, "search_terms", return_value=terms):
                records, said = kanoon.lookup("legal drinking age", None, self.session(Server()))
            self.assertEqual([r["section_title"] for r in records], ["Rajasthan Excise Act, 1950"])
            self.assertEqual(said, notice)
            self.assertIn("State of Rajasthan", kanoon.context_block(records[0], "drinking age"))

    def test_the_same_question_is_not_paid_for_twice(self):
        self.lookup(Server())
        again = Server()
        records, _ = self.lookup(again)
        self.assertEqual((len(records), again.calls), (2, []))

    def test_total_limit_stops_requests_before_they_are_sent(self):
        self.settings["INDIANKANOON_LIMIT"] = "0.60"
        server = Server()
        _, notice = self.lookup(server)
        self.assertIn("spending limit", notice)
        self.assertEqual(len(server.calls), 1)

    def test_one_question_cannot_pass_its_own_limit(self):
        session = self.session(Server())
        with self.assertRaises(kanoon.KanoonError):
            for i in range(10):
                session.search(f"term{i}", "laws")
        self.assertLessEqual(session.paise, kanoon.QUESTION_PAISE)

    def test_problems_are_explained_without_the_key(self):
        for status in (403, 500):
            records, notice = self.lookup(Server(status))
            self.assertEqual(records, [])
            self.assertTrue(notice)
            self.assertNotIn("test-key", notice)

    def test_no_key_means_no_request(self):
        self.settings.clear()
        server = Server()
        self.assertIn("INDIANKANOON_API_KEY", self.lookup(server)[1])
        self.assertEqual(server.calls, [])

    def test_search_words_cannot_add_filters(self):
        self.assertEqual(kanoon.clean_terms('murder doctypes: laws "x"'), "murder doctypes x")

    def test_long_ruling_is_shortened_to_the_matching_part(self):
        text = "\n\n".join(f"Paragraph {i} about procedure. " * 12 for i in range(60))
        text += "\n\nThe ransom demand was proved beyond doubt."
        short = kanoon.passages(text, "ransom demand")
        self.assertIn("ransom demand was proved", short)
        self.assertIn("[...]", short)
        self.assertLess(len(short), kanoon.PASSAGE_CHARS + 100)

    def test_saved_document_rejects_other_paths(self):
        self.assertIsNone(kanoon.saved_document("IK_../../.env"))

    def run_research(self, online, result=None):
        model = Model()
        records = self.lookup(Server())[0]
        with patch("agents.hybrid_search", return_value=["ITA2000_S066C"]), \
                patch("agents.search_chunks", return_value=[]), \
                patch("agents.kanoon.lookup", return_value=result or (records, "")) as lookup:
            return list(agents.research("murder?", model, online=online)), model, lookup

    def test_answer_cites_an_online_source(self):
        events, model, _ = self.run_research(True)
        self.assertEqual([e["type"] for e in events], ["online", "sections", "drafting", "checking", "answer"])
        self.assertEqual(events[-1]["status"], "verified")
        self.assertEqual(events[-1]["sources"]["IK_3"]["court"], "Supreme Court of India")
        self.assertIn("rarest of rare", str(model.prompts[0]))

    def test_online_search_is_off_unless_asked(self):
        events, _, lookup = self.run_research(False)
        lookup.assert_not_called()
        self.assertNotIn("online", [e["type"] for e in events])

    def test_local_answer_survives_an_online_failure(self):
        events, _, _ = self.run_research(True, ([], "Indian Kanoon couldn't be reached."))
        self.assertIn("couldn't be reached", events[-1]["notice"])


if __name__ == "__main__":
    unittest.main()
