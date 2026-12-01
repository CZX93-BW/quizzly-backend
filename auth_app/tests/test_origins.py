"""Check request origins without modifying the provided frontend."""

from django.test import override_settings
from rest_framework.test import APITestCase

from auth_app.models import User

ORIGIN = "http://127.0.0.1:5500"


@override_settings(CORS_ALLOWED_ORIGINS=[ORIGIN])
class ApiOriginTests(APITestCase):
    """Reject unsafe requests before they can change account data."""

    def setUp(self):
        """Prepare a valid registration independent of authentication."""
        self.payload = {
            "username": "sample_user",
            "email": "sample@example.test",
            "password": "Ab1234",
            "confirmed_password": "Ab1234",
        }

    def test_untrusted_or_missing_origin_cannot_create_accounts(self):
        """Reject null, missing, malformed and misleading source origins."""
        cases = (
            {},
            {"HTTP_ORIGIN": "null"},
            {"HTTP_ORIGIN": "http://127.0.0.1:5501"},
            {"HTTP_ORIGIN": ORIGIN + ".example.test"},
            {"HTTP_REFERER": "http://[invalid"},
            {"HTTP_ORIGIN": "null", "HTTP_REFERER": ORIGIN},
        )
        for headers in cases:
            with self.subTest(headers=headers):
                self.client.credentials(**headers)
                response = self.client.post(
                    "/api/register/", self.payload, format="json"
                )
                self.assertEqual(response.status_code, 403)
        self.assertFalse(User.objects.exists())

    def test_referer_fallback_creates_account(self):
        """Trust a matching Referer only when Origin is absent."""
        self.client.credentials(HTTP_REFERER=ORIGIN + "/register.html")
        response = self.client.post(
            "/api/register/", self.payload, format="json"
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(User.objects.count(), 1)

    def test_preflight_allows_frontend_json_requests(self):
        """Allow frontend credentials without requiring a CSRF header."""
        response = self.client.options(
            "/api/register/",
            HTTP_ORIGIN=ORIGIN,
            HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST",
            HTTP_ACCESS_CONTROL_REQUEST_HEADERS="content-type",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Access-Control-Allow-Origin"], ORIGIN)
        self.assertEqual(response["Access-Control-Allow-Credentials"], "true")

    def test_empty_posts_still_require_a_trusted_origin(self):
        """Apply origin checks even without a request body or content type."""
        for headers, expected in (({}, 403), ({"HTTP_ORIGIN": ORIGIN}, 400)):
            with self.subTest(headers=headers):
                response = self.client.generic(
                    "POST", "/api/register/", content_type="", **headers
                )
                self.assertEqual(response.status_code, expected)
        self.assertFalse(User.objects.exists())
