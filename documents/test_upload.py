import tempfile

import pymupdf
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse


def make_pdf():
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72, 72), "Drink clean water.")
        return pdf.tobytes()


class UploadTests(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        override = override_settings(MEDIA_ROOT=folder.name)
        override.enable()
        self.addCleanup(override.disable)
        self.client.force_login(User.objects.create_user("boss", is_staff=True))

    def upload(self, content, name="guide.pdf"):
        file = SimpleUploadedFile(name, content, content_type="application/pdf")
        return self.client.post(reverse("document-upload"), {"file": file})

    def test_valid(self):
        self.assertEqual(self.upload(make_pdf()).status_code, 201)

    def test_duplicate(self):
        content = make_pdf()
        self.upload(content)
        self.assertEqual(self.upload(content).status_code, 409)

    def test_wrong_extension(self):
        self.assertEqual(self.upload(make_pdf(), "a.txt").status_code, 415)

    def test_fake_pdf(self):
        self.assertEqual(self.upload(b"hello").status_code, 415)

    def test_corrupted(self):
        self.assertEqual(self.upload(b"%PDF-1.7\nbroken").status_code, 400)

    def test_empty(self):
        self.assertEqual(self.upload(b"").status_code, 400)

    @override_settings(MAX_UPLOAD_SIZE=10)
    def test_too_large(self):
        self.assertEqual(self.upload(make_pdf()).status_code, 413)