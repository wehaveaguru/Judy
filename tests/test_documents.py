"""Reading, searching and deleting the user's documents. No network, no model calls."""
import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pymupdf
from docx import Document
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

import agents
import backend
from retrieval import documents
from verifier import ClaimCheck, Verdict, check_quotes

RENT = "The tenant shall pay a monthly rent of Rs. 18,500 on or before the fifth day of each month."


def pdf(pages, scan=False):
    out = pymupdf.open()
    for text in pages:
        page = out.new_page()
        page.insert_textbox((60, 60, 540, 800), text, fontsize=11)
        if scan:
            pix = page.get_pixmap(dpi=150)
            out.delete_page(-1)
            page = out.new_page()
            page.insert_image(page.rect, pixmap=pix)
    return out.tobytes()


def fake_embed(texts):
    return np.array([np.frombuffer(hashlib.sha256(t.encode()).digest(), np.uint8) / 255 for t in texts], np.float32)


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for p in (patch.object(documents, "STORE", Path(folder.name)), patch.object(documents, "_embed", fake_embed),
                  patch("backend.prepare_search")):
            p.start()
            self.addCleanup(p.stop)

    def add(self, name, data):
        return list(documents.add(name, data))[-1]

    def refused(self, name, data, words):
        with self.assertRaises(documents.DocumentError) as caught:
            self.add(name, data)
        self.assertIn(words, str(caught.exception))


class ReadingTest(Case):
    def test_pdf_keeps_page_numbers(self):
        doc = self.add("lease.pdf", pdf(["Lease agreement between Asha and Ravi for a flat.", RENT]))
        self.assertEqual((doc["pages"], doc["unit"], doc["scanned"]), (2, "Page", 0))
        page = documents.page(f"DOC_{doc['id']}_P002")
        self.assertIn("18,500", page["text"])
        self.assertEqual(page["place"], "Page 2 of 2")

    def test_scanned_page_is_read_and_marked(self):
        doc = self.add("scan.pdf", pdf([RENT], scan=True))
        self.assertEqual((doc["scanned"], doc["unclear"]), (1, False))
        page = documents.page(f"DOC_{doc['id']}_P001")
        self.assertIn("monthly rent", page["text"])
        self.assertIn("scan", page["note"])

    def test_word_file_keeps_tables_in_order(self):
        file, out = Document(), io.BytesIO()
        file.add_paragraph("Before the table")
        table = file.add_table(1, 2)
        table.cell(0, 0).text, table.cell(0, 1).text = "Deposit", "Rs. 50,000"
        file.add_paragraph("After the table")
        file.save(out)
        text = documents.page(f"DOC_{self.add('a.docx', out.getvalue())['id']}_P001")["text"]
        self.assertLess(text.index("Before"), text.index("Deposit | Rs. 50,000"))
        self.assertLess(text.index("Deposit"), text.index("After"))

    def test_unusable_files_are_explained(self):
        locked = pymupdf.open(stream=pdf(["secret"]), filetype="pdf").tobytes(
            encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="x", owner_pw="y")
        self.refused("locked.pdf", locked, "password")
        self.refused("broken.pdf", b"%PDF-1.7 nonsense", "")
        self.refused("run.exe", b"MZ\x00\x00", "isn't supported")
        self.refused("old.doc", b"\xd0\xcf\x11\xe0", ".docx")
        self.refused("empty.txt", b"", "empty")
        self.refused("blank.pdf", pdf([""]), "No readable text")
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("a.txt", "not a Word file")
        self.refused("fake.docx", archive.getvalue(), "couldn't be opened")
        self.assertEqual(list(documents.STORE.iterdir()), [])      # nothing half-saved

    def test_joined_letters_are_separated(self):
        doc = self.add("a.txt", "The two notices di\ufb00er on the \ufb01rst point.".encode())
        self.assertIn("differ on the first", documents.page(f"DOC_{doc['id']}_P001")["text"])

    def test_names_cannot_leave_the_folder(self):
        doc = self.add("..\\..\\[DOC_1]evil.txt", RENT.encode())
        self.assertNotRegex(doc["name"], r"[\\/\[\]]")
        for bad in ("DOC_../../.env_P001", "DOC_FFFFFFFF_P001", f"DOC_{doc['id']}_P999"):
            self.assertIsNone(documents.page(bad))


class SearchTest(Case):
    def long(self):
        pages = [f"Clause {i}. General wording about upkeep of common areas and lifts. " * 20 for i in range(1, 30)]
        pages[17] = RENT
        return self.add("long.pdf", pdf(pages))

    def test_finds_the_right_page_in_a_long_file(self):
        found, complete = documents.find([self.long()["id"]], "How much is the monthly rent?", 4000)
        self.assertIn("P018", " ".join(r["id"] for r in found))
        self.assertFalse(complete)
        self.assertLess(sum(len(r["text"]) for r in found), 4200)

    def test_analysis_covers_the_start_the_end_and_the_money(self):
        found, complete = documents.find([self.long()["id"]], "", 9000, analyse=True)
        self.assertLessEqual({"001", "018", "029"}, {r["id"][-3:] for r in found})
        self.assertFalse(complete)

    def test_short_file_is_used_whole(self):
        doc = self.add("short.txt", RENT.encode())
        found, complete = documents.find([doc["id"]], "anything", 4000)
        self.assertEqual((found[0]["text"], complete), (RENT, True))


class Model:
    def __init__(self, replies, evidence):
        self.replies, self.evidence, self.prompts = list(replies), evidence, []

    def invoke(self, messages):
        self.prompts.append(str(messages))
        return AIMessage(self.replies.pop(0))

    def with_structured_output(self, _schema):
        return RunnableLambda(lambda _: Verdict(claims=[
            ClaimCheck(claim="c", supported=True, evidence_id=self.evidence)]))


class AnswerTest(Case):
    def test_a_quote_cited_to_the_wrong_page_is_corrected(self):
        sources = {"A": "nothing relevant", "B": "Full refund period: 14 days from signing"}
        problem, = check_quotes('It says "14 days from signing".', sources["A"], sources)
        self.assertIn("is in B. Cite B", problem)
        self.assertIn("not in the sources", check_quotes('It says "30 days from signing".', sources["A"], sources)[0])

    def test_answer_cites_a_page(self):
        doc = self.add("lease.txt", RENT.encode())
        source = f"DOC_{doc['id']}_P001"
        model = Model([f"The agreement sets a rent of Rs. 18,500 [{source}]."], source)
        with patch("agents.hybrid_search", return_value=[]):
            *_, last = agents.research("How much is the rent?", model, doc_ids=[doc["id"]])
        self.assertEqual((last["status"], last["ids"]), ("verified", [source]))
        self.assertEqual(last["sources"][source]["section_title"], "lease.txt")
        self.assertIn("18,500", model.prompts[0])

    def test_analysis_uses_only_the_document(self):
        doc = self.add("lease.txt", RENT.encode())
        source = f"DOC_{doc['id']}_P001"
        with patch("agents.hybrid_search") as law, patch("agents.kanoon.lookup") as online:
            *_, last = agents.research("x", Model([f"- **Money:** Rs. 18,500 a month [{source}]"], source),
                                       online=True, doc_ids=[doc["id"]], analyse=True)
        law.assert_not_called()
        online.assert_not_called()
        self.assertEqual(last["status"], "verified")

    def test_follow_up_is_made_complete_before_searching(self):
        model = Model(["What is the penalty for a second misleading advertisement?", agents.NOT_FOUND], "")
        with patch("agents.hybrid_search", return_value=["CPA2019_S021"]) as search, \
                patch("agents.search_chunks", return_value=[]):
            first, *_ = agents.research("And a second time?", model, history=[{"question": "q", "answer": "a"}])
        self.assertEqual(first["type"], "understood")
        self.assertIn("second misleading", search.call_args[0][0])


class ApiTest(Case):
    def setUp(self):
        super().setUp()
        self.client = TestClient(backend.app)

    def upload(self, **headers):
        return self.client.post("/api/documents", files={"file": ("a.txt", RENT.encode())}, headers=headers)

    def test_add_read_and_delete(self):
        doc = json.loads(self.upload().text.splitlines()[-1])
        source = f"/api/sections/DOC_{doc['id']}_P001"
        self.assertEqual(self.client.get(source).json()["text"], RENT)
        self.assertEqual(self.client.delete(f"/api/documents/{doc['id']}").status_code, 204)
        self.assertEqual(self.client.get(source).status_code, 404)
        self.assertEqual(self.client.post("/api/ask", json={"qn": "q", "documents": [doc["id"]]}).status_code, 410)

    def test_bad_file_gives_a_message(self):
        res = self.client.post("/api/documents", files={"file": ("a.exe", b"MZ\0")})
        self.assertEqual(json.loads(res.text)["type"], "error")

    def test_other_websites_are_refused(self):
        self.assertEqual(self.upload(origin="https://evil.example").status_code, 403)
        self.assertEqual(self.client.get("/api/acts", headers={"host": "evil.example"}).status_code, 400)
        self.assertEqual(self.upload(origin="http://testserver").status_code, 200)


if __name__ == "__main__":
    unittest.main()
