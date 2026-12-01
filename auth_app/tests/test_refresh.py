"""Verify refresh-cookie authentication and access-token renewal."""

from datetime import timedelta

from django.test import override_settings
from rest_framework.test import APITestCase
from rest_framework_simplejwt.token_blacklist.models import OutstandingToken
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from auth_app.models import User

ORIGIN = "http://127.0.0.1:5500"


@override_settings(
    CORS_ALLOWED_ORIGINS=[ORIGIN],
    ROOT_URLCONF="auth_app.tests.test_login",
)
class RefreshTests(APITestCase):
    """Use the frontend's empty POST without requiring a valid access token."""

    @classmethod
    def setUpTestData(cls):
        """Create an account for isolated token lifecycle tests."""
        cls.user = User.objects.create_user(
            username="sample_user",
            email="sample@example.test",
            password="Ab1234",
        )

    def setUp(self):
        """Obtain real cookies through the public login endpoint."""
        self.client.credentials(HTTP_ORIGIN=ORIGIN)
        response = self.client.post(
            "/api/login/",
            {
                "username": "sample_user",
                "password": "Ab1234",
            },
            format="json",
        )
        self.access = response.cookies["access_token"].value
        self.refresh_token = response.cookies["refresh_token"].value

    def refresh(self):
        """Match the frontend request without a body or Content-Type."""
        return self.client.generic(
            "POST", "/api/token/refresh/", content_type=""
        )

    def test_renews_only_access_cookie_with_exact_response(self):
        """Retain the refresh token and issue a distinct usable access JWT."""
        response = self.refresh()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"detail": "Token refreshed"})
        self.assertEqual(set(response.cookies), {"access_token"})
        cookie = response.cookies["access_token"]
        self.assertNotEqual(cookie.value, self.access)
        self.assertTrue(cookie["httponly"])
        self.assertFalse(cookie["secure"])
        self.assertEqual(cookie["path"], "/api/")
        self.assertEqual(cookie["samesite"], "Lax")
        self.assertEqual(cookie["max-age"], 900)
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertEqual(
            self.client.cookies["refresh_token"].value, self.refresh_token
        )
        self.assertEqual(OutstandingToken.objects.count(), 1)
        self.assertEqual(
            self.client.get("/api/probe/").json(), {"id": self.user.pk}
        )
        self.assertEqual(
            self.client.post(
                "/api/token/refresh/", {}, format="json"
            ).status_code,
            200,
        )

    def test_missing_expired_and_invalid_access_do_not_block_refresh(self):
        """Authenticate exclusively through refresh, ignoring access state."""
        expired = AccessToken(self.access)
        expired.set_exp(lifetime=timedelta(seconds=-1))
        for value in (None, str(expired), "invalid-access"):
            with self.subTest(value=value is None):
                self.client.cookies.pop("access_token", None)
                if value is not None:
                    self.client.cookies["access_token"] = value
                self.assertEqual(self.refresh().status_code, 200)
                self.assertEqual(
                    self.client.get("/api/probe/").status_code, 200
                )

    def test_rejects_missing_invalid_expired_and_access_tokens(self):
        """Never accept an access token or malformed value as refresh."""
        expired = RefreshToken(self.refresh_token)
        expired.set_exp(lifetime=timedelta(seconds=-1))
        for value in (None, "invalid", str(expired), self.access):
            with self.subTest(value=value is None):
                self.client.cookies.pop("refresh_token", None)
                if value is not None:
                    self.client.cookies["refresh_token"] = value
                response = self.refresh()
                self.assertEqual(response.status_code, 401)
                self.assertFalse(response.cookies)

    def test_rejects_blacklisted_refresh(self):
        """Check the blacklist before issuing a replacement access token."""
        RefreshToken(self.refresh_token).blacklist()
        self.assertEqual(self.refresh().status_code, 401)

    def test_rejects_changed_or_deleted_accounts(self):
        """Check account activity, password state and revocation on refresh."""
        changes = (
            {"auth_version": 1},
            {"auth_version": 0, "is_active": False},
            {"is_active": True, "password": "!unusable"},
        )
        for change in changes:
            with self.subTest(change=change):
                User.objects.filter(pk=self.user.pk).update(**change)
                self.assertEqual(self.refresh().status_code, 401)
        self.user.delete()
        self.assertEqual(self.refresh().status_code, 401)

    def test_body_and_authorization_header_cannot_replace_cookie(self):
        """Accept refresh credentials only from their documented cookie."""
        self.client.cookies.pop("refresh_token")
        self.client.credentials(
            HTTP_ORIGIN=ORIGIN,
            HTTP_AUTHORIZATION="Bearer " + self.refresh_token,
        )
        response = self.client.post(
            "/api/token/refresh/",
            {"refresh": self.refresh_token},
            format="json",
        )
        self.assertEqual(response.status_code, 401)

    def test_rejects_foreign_origin_and_get(self):
        """Protect bodyless browser requests and require POST."""
        self.client.credentials(HTTP_ORIGIN="http://127.0.0.1:5501")
        self.assertEqual(self.refresh().status_code, 403)
        self.client.credentials(HTTP_ORIGIN=ORIGIN)
        self.assertEqual(
            self.client.get("/api/token/refresh/").status_code, 405
        )
