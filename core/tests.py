from unittest.mock import patch

from django.db import OperationalError
from django.test import TestCase
from django.urls import reverse


class HealthCheckTests(TestCase):
    def test_healthy(self):
        response = self.client.get(reverse("health-check"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok", "database": "connected"})

    def test_database_down(self):
        with patch("core.views.connection.cursor", side_effect=OperationalError):
            with self.assertLogs("core.views", level="ERROR"):
                response = self.client.get(reverse("health-check"))
        self.assertEqual(response.status_code, 503)

    def test_post_not_allowed(self):
        response = self.client.post(reverse("health-check"))
        self.assertEqual(response.status_code, 405)