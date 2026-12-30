from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import Document


class PermissionTests(TestCase):
    def setUp(self):
        self.document = Document.objects.create(name="a.pdf")
        self.url = reverse("document-detail", args=[self.document.id])

    def test_anyone_can_view(self):
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_anonymous_cannot_change(self):
        upload = self.client.post(reverse("document-upload"))
        self.assertEqual(upload.status_code, 401)
        self.assertEqual(self.client.delete(self.url).status_code, 401)

    def test_normal_user_cannot_delete(self):
        self.client.force_login(User.objects.create_user("guest"))
        self.assertEqual(self.client.delete(self.url).status_code, 403)

    def test_admin_can_edit(self):
        self.client.force_login(User.objects.create_user("boss", is_staff=True))
        with patch("documents.views.get_collection") as collection:
            collection.return_value.get.return_value = {"ids": [], "metadatas": []}
            response = self.client.patch(
                self.url, {"title": "New"}, content_type="application/json"
            )
        self.assertEqual(response.json()["title"], "New")