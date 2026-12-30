from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from documents.models import Document


class RetrievalTests(TestCase):
    def setUp(self):
        self.collection = patch("rag.retriever.get_collection").start()
        embedder = patch("rag.retriever.get_embedder").start()
        embedder.return_value.embed_query.return_value = [0.1] * 384
        self.addCleanup(patch.stopall)
        self.document = Document.objects.create(
            name="guide.pdf", status=Document.Status.COMPLETED
        )
        self.client.force_login(User.objects.create_user("reader"))

    def set_result(self, distance):
        metadata = {
            "document_id": str(self.document.id),
            "document_name": "guide.pdf",
            "page_number": 2,
            "chunk_id": "c1",
            "source": "guide.pdf, page 2",
        }
        self.collection.return_value.query.return_value = {
            "documents": [["Wash your hands."]],
            "metadatas": [[metadata]],
            "distances": [[distance]],
        }

    def ask(self, question="How do I stay clean?"):
        return self.client.post(
            reverse("rag-retrieve"),
            {"question": question},
            content_type="application/json",
        )

    def test_relevant(self):
        self.set_result(0.2)
        self.assertEqual(self.ask().json()["sources"][0]["page_number"], 2)

    def test_irrelevant(self):
        self.set_result(0.9)
        self.assertFalse(self.ask().json()["found"])

    def test_no_completed_documents(self):
        Document.objects.all().delete()
        self.assertFalse(self.ask().json()["found"])
        self.collection.assert_not_called()

    def test_invalid_question(self):
        self.assertEqual(self.ask(" ").status_code, 400)

    def test_store_down(self):
        self.collection.side_effect = RuntimeError("down")
        self.assertEqual(self.ask().status_code, 503)

    def test_login_required(self):
        self.client.logout()
        self.assertEqual(self.ask().status_code, 401)