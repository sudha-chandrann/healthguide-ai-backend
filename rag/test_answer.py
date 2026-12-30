from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .llm import GroundedAnswer

CHUNK = {
    "text": "Wash your hands.",
    "distance": 0.2,
    "metadata": {
        "document_id": "d1",
        "document_name": "guide.pdf",
        "page_number": 2,
        "chunk_id": "c1",
        "source": "guide.pdf, page 2",
    },
}


class AskTests(TestCase):
    def setUp(self):
        self.retrieve = patch("rag.graph.retrieve", return_value=[CHUNK]).start()
        self.llm = patch("rag.graph.get_llm").start()
        self.addCleanup(patch.stopall)
        self.client.force_login(User.objects.create_user("reader"))

    def ask(self, sufficient=True, label="S1"):
        self.llm.return_value.invoke.return_value = GroundedAnswer(
            sufficient=sufficient, answer=f"Wash hands [{label}].", citations=[label]
        )
        return self.client.post(
            reverse("rag-ask"),
            {"question": "How do I stay clean?"},
            content_type="application/json",
        )

    def test_answer_with_citation(self):
        self.assertEqual(self.ask().json()["citations"][0]["page_number"], 2)

    def test_insufficient(self):
        self.assertFalse(self.ask(sufficient=False).json()["answered"])

    def test_invented_source(self):
        self.assertFalse(self.ask(label="S9").json()["answered"])

    def test_no_evidence_skips_llm(self):
        self.retrieve.return_value = []
        self.assertFalse(self.ask().json()["answered"])
        self.llm.assert_not_called()

    def test_llm_failure(self):
        self.llm.side_effect = RuntimeError("down")
        self.assertEqual(self.ask().status_code, 503)