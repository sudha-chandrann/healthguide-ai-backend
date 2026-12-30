import uuid
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import Document


class DocumentApiTests(TestCase):
    def setUp(self):
        self.document = Document.objects.create(name="sample.pdf")
        self.url = reverse("document-detail", args=[self.document.id])
        self.collection = patch("documents.views.get_collection").start().return_value
        self.collection.count.return_value = 5
        self.addCleanup(patch.stopall)
        self.client.force_login(User.objects.create_user("boss", is_staff=True))

    def test_list(self):
        self.assertEqual(self.client.get(reverse("document-list")).json()["count"], 1)

    def test_invalid_query(self):
        response = self.client.get(reverse("document-list"), {"page": 0})
        self.assertEqual(response.status_code, 400)

    def test_detail(self):
        self.assertEqual(self.client.get(self.url).json()["name"], "sample.pdf")

    def test_missing(self):
        url = reverse("document-detail", args=[uuid.uuid4()])
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_status(self):
        url = reverse("document-status", args=[self.document.id])
        self.assertEqual(self.client.get(url).json()["status"], "pending")

    def test_stats(self):
        data = self.client.get(reverse("document-stats")).json()
        self.assertEqual(data["by_status"]["pending"], 1)
        self.assertEqual(data["total_chunks"], 5)

    def test_stats_without_chroma(self):
        self.collection.count.side_effect = RuntimeError("down")
        data = self.client.get(reverse("document-stats")).json()
        self.assertEqual(data["vector_store"], "unavailable")

    def test_delete(self):
        self.assertEqual(self.client.delete(self.url).status_code, 200)
        self.assertFalse(Document.objects.exists())

    def test_delete_without_chroma(self):
        self.collection.delete.side_effect = RuntimeError("down")
        self.assertEqual(self.client.delete(self.url).status_code, 503)
        self.assertTrue(Document.objects.exists())

    def test_cannot_delete_while_processing(self):
        self.document.status = Document.Status.PROCESSING
        self.document.save()
        self.assertEqual(self.client.delete(self.url).status_code, 409)