import uuid
from unittest.mock import patch

import chromadb
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from documents.models import Document

from .llm import GroundedAnswer, Route


class ChatTests(TestCase):
    """Real database and in-memory ChromaDB; the AI models are faked."""

    def setUp(self):
        self.collection = chromadb.EphemeralClient().create_collection(
            uuid.uuid4().hex, metadata={"hnsw:space": "cosine"}
        )
        patch("rag.retriever.get_collection", return_value=self.collection).start()
        embedder = patch("rag.retriever.get_embedder").start().return_value
        embedder.embed_query.return_value = [1.0, 0.0]
        self.router = patch("rag.chat_graph.get_router_llm").start().return_value
        self.chat_llm = patch("rag.chat_graph.get_chat_llm").start().return_value
        self.answer_llm = patch("rag.graph.get_llm").start().return_value
        self.addCleanup(patch.stopall)

        self.client.force_login(User.objects.create_user("asha"))
        self.chat_id = self.client.post(reverse("chat-list")).json()["id"]

    def add_document(self, name, chunks=1):
        document = Document.objects.create(name=name, status="completed")
        for number in range(chunks):
            chunk_id = f"{name}-{number}"
            self.collection.add(
                ids=[chunk_id],
                documents=["Thirst is a symptom."],
                embeddings=[[1.0, 0.0]],
                metadatas=[{
                    "document_id": str(document.id), "document_name": name,
                    "page_number": number + 1, "chunk_id": chunk_id,
                    "source": f"{name}, page {number + 1}",
                }],
            )

    def send(self, text, kind="health", standalone=None):
        self.router.invoke.return_value = Route(
            kind=kind, standalone_question=standalone or text # type: ignore
        )
        return self.client.post(
            reverse("chat-send", args=[self.chat_id]),
            {"question": text},
            content_type="application/json",
        )

    def messages(self):
        url = reverse("chat-detail", args=[self.chat_id])
        return self.client.get(url).json()["messages"]

    def test_greeting_does_not_search(self):
        self.chat_llm.invoke.return_value.text = "Hello!"
        with patch("rag.graph.retrieve") as search:
            self.assertEqual(self.send("Hi", "general").json()["content"], "Hello!")
        search.assert_not_called()
        self.assertEqual([m["role"] for m in self.messages()], ["user", "assistant"])

    def test_answer_cites_several_documents(self):
        self.add_document("a.pdf", chunks=8)
        self.add_document("b.pdf")
        self.answer_llm.invoke.return_value = GroundedAnswer(
            sufficient=True, answer="Thirst [S1][S2].", citations=["S1", "S2"]
        )
        data = self.send("Is thirst a symptom?").json()
        names = {c["document_name"] for c in data["citations"]}
        self.assertEqual(names, {"a.pdf", "b.pdf"})
        self.assertNotIn("[S1]", data["content"])

    def test_no_evidence_is_stated(self):
        data = self.send("What is gout?").json()
        self.assertIn("sufficient evidence", data["content"])
        self.answer_llm.invoke.assert_not_called()

    def test_follow_up_uses_history(self):
        self.send("What is diabetes?")
        with patch("rag.graph.retrieve", return_value=[]) as search:
            self.send("How is it treated?", standalone="How is diabetes treated?")
        search.assert_called_once_with("How is diabetes treated?")
        sent = self.router.invoke.call_args.args[0]
        self.assertIn(("human", "What is diabetes?"), sent)

    def test_failure_keeps_question_and_retry_does_not_repeat_it(self):
        self.chat_llm.invoke.side_effect = RuntimeError("secret")
        response = self.send("Hello", "general")
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("secret", response.json()["error"])
        self.assertEqual(len(self.messages()), 1)
        self.chat_llm.invoke.side_effect = None
        self.chat_llm.invoke.return_value.text = "Hi"
        self.send("Hello", "general")
        self.assertEqual(len(self.messages()), 2)

    def test_chats_are_separate(self):
        self.send("What is gout?")
        self.chat_id = self.client.post(reverse("chat-list")).json()["id"]
        self.assertEqual(self.messages(), [])

    def test_rename_and_delete(self):
        url = reverse("chat-detail", args=[self.chat_id])
        response = self.client.patch(
            url, {"title": "My chat"}, content_type="application/json"
        )
        self.assertEqual(response.json()["title"], "My chat")
        self.assertEqual(self.client.delete(url).status_code, 200)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_other_users_cannot_open_chat(self):
        self.client.force_login(User.objects.create_user("ravi"))
        url = reverse("chat-detail", args=[self.chat_id])
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_login_required(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse("chat-list")).status_code, 401)