"""The answer step, using fake models: no API calls and no cost."""
import unittest
from unittest.mock import Mock, patch

import httpx
from groq import RateLimitError
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

import agents
from retrieval.statutes import chunk_section, load_sections
from verifier import ClaimCheck, Verdict, check_quotes, verify

IDS = ["ITA2000_S066C", "CPA2019_S002"]
GOOD = "Up to three years in prison [ITA2000_S066C]."


def verdict(supported=True, evidence="ITA2000_S066C"):
    return Verdict(claims=[ClaimCheck(claim="c", supported=supported, evidence_id=evidence,
                                      issue="" if supported else "wrong period")])


class FakeModel:
    def __init__(self, drafts, verdicts):
        self.drafts, self.verdicts = list(drafts), list(verdicts)
        self.prompts, self.checked = [], []

    def invoke(self, messages):
        self.prompts.append(messages)
        return AIMessage(self.drafts.pop(0))

    def with_structured_output(self, _schema):
        def check(prompt):
            self.checked.append(prompt.to_messages()[-1].content)
            return self.verdicts.pop(0)
        return RunnableLambda(check)


def ask(model, ids=IDS):
    with patch("agents.hybrid_search", return_value=ids), \
            patch("agents.search_chunks", return_value=["CPA2019_S002#9"]):
        return agents.answer_question("identity theft?", model)


class AnswerTest(unittest.TestCase):
    def test_verified_answer_is_returned_unchanged(self):
        model = FakeModel([GOOD], [verdict()])
        self.assertEqual(ask(model), GOOD)
        self.assertNotIn("response_metadata", model.checked[0])

    def test_checker_sees_only_the_cited_sources(self):
        model = FakeModel([GOOD], [verdict()])
        ask(model)
        self.assertIn("[ITA2000_S066C] Information", model.checked[0])
        self.assertNotIn("CPA2019_S002", model.checked[0])

    def test_rejected_draft_is_shown_to_the_model_then_fixed(self):
        bad = "Up to ten years in prison [ITA2000_S066C]."
        model = FakeModel([bad, GOOD], [verdict(False), verdict()])
        self.assertEqual(ask(model), GOOD)
        self.assertIn(bad, str(model.prompts[1]))
        self.assertIn("wrong period", str(model.prompts[1]))

    def test_answer_that_never_passes_is_withheld(self):
        n = agents.MAX_DRAFTS
        reply = ask(FakeModel([GOOD] * n, [verdict(False)] * n))
        self.assertNotIn("three years", reply)
        self.assertIn("couldn't", reply)

    def test_no_results_means_no_model_call(self):
        model = FakeModel([], [])
        self.assertIn(agents.NOT_FOUND, ask(model, ids=[]))
        self.assertEqual(model.prompts, [])

    def test_not_found_reply_drops_any_extra_claims(self):
        model = FakeModel([agents.NOT_FOUND + ". But usually it is 9 years."], [])
        self.assertNotIn("9 years", ask(model))

    def test_long_section_is_shortened_openly(self):
        r = load_sections()["CPA2019_S002"]
        text = agents.section_text(r, ["CPA2019_S002#9"])
        self.assertIn(chunk_section(r)[9]["raw"], text)
        self.assertIn("[...]", text)
        self.assertLess(len(text), agents.SECTION_CHARS + 100)


class VerifierTest(unittest.TestCase):
    def test_bad_citations_fail_without_a_model(self):
        for answer in ("Three years.", "Three years [ITA2000_S999]."):
            self.assertFalse(verify("ctx", answer, None, IDS).ok)

    def test_uncited_paragraph_fails(self):
        answer = GOOD + "\n\nSo a court will usually send the offender to prison for this."
        self.assertIn("no citation", verify("ctx", answer, None, IDS).problems[0])

    def test_quotes_must_match_the_source(self):
        source = "even after 2[according] maximum weightage to the\nmitigating circumstances"
        self.assertEqual(check_quotes("“after according maximum weightage … mitigating circumstances”", source), [])
        self.assertEqual(len(check_quotes("“after giving maximum weightage”", source)), 1)

    def test_fails_closed(self):
        for v in (None, Verdict(claims=[]), verdict(evidence=None), verdict(evidence="ITA2000_S001")):
            self.assertFalse(verify("ctx", GOOD, FakeModel([], [v]), IDS).ok)

    def test_one_bad_claim_fails_the_answer(self):
        v = Verdict(claims=verdict().claims + verdict(False).claims)
        self.assertFalse(verify("ctx", GOOD, FakeModel([], [v]), IDS).ok)


class BackupModelTest(unittest.TestCase):
    def limit(self):
        return RateLimitError("limit", response=httpx.Response(429, request=httpx.Request("POST", "http://x")), body=None)

    def test_backup_takes_over_and_the_answer_says_so(self):
        main, backup = Mock(), Mock()
        main.invoke.side_effect = self.limit()
        backup.invoke.return_value.text = agents.NOT_FOUND
        with patch("agents.get_model", side_effect=lambda name=agents.MODEL: main if name == agents.MODEL else backup), \
                patch("agents.hybrid_search", return_value=["ITA2000_S066C"]), patch("agents.search_chunks", return_value=[]):
            *_, last = agents.research("q")
        self.assertIn("backup model", last["notice"])

    def test_no_paid_search_once_both_models_are_at_their_limit(self):
        spent = Mock()
        spent.invoke.side_effect = self.limit()
        spent.with_structured_output.return_value.invoke.side_effect = self.limit()
        with patch("agents.get_model", return_value=spent), patch("agents.hybrid_search", return_value=[]), \
                patch("retrieval.kanoon.httpx.Client") as web, self.assertRaises(RateLimitError):
            list(agents.research("q", online=True))
        self.assertEqual(web.return_value.mock_calls, [])     # nothing was requested


if __name__ == "__main__":
    unittest.main()
