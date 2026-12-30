from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse


class AccountTests(TestCase):
    def send(self, name, username="asha", password="Gr33n-River-2026"):
        return self.client.post(
            reverse(name),
            {"username": username, "password": password},
            content_type="application/json",
        )

    def test_register(self):
        self.assertEqual(self.send("auth-register").status_code, 201)
        self.assertFalse(User.objects.get(username="asha").is_staff)

    def test_duplicate(self):
        self.send("auth-register")
        self.assertEqual(self.send("auth-register").status_code, 400)

    def test_weak_password(self):
        self.assertEqual(self.send("auth-register", password="123").status_code, 400)

    def test_wrong_password(self):
        User.objects.create_user("asha", password="Gr33n-River-2026")
        self.assertEqual(self.send("auth-login", password="bad").status_code, 401)

    def test_retrieval_needs_login(self):
        self.assertEqual(self.client.post(reverse("rag-ask")).status_code, 401)