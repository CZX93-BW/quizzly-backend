"""Verify logout revocation, cookie deletion and frontend compatibility."""

from datetime import timedelta
from unittest.mock import patch

from django.db import DatabaseError
from django.test import override_settings
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from auth_app.models import User
from auth_app.services.tokens import set_auth_cookies

ORIGIN = "http://127.0.0.1:5500"


@override_settings(
    CORS_ALLOWED_ORIGINS=[ORIGIN],
    ROOT_URLCONF="auth_app.tests.test_login",
)
class LogoutTests(APITestCase):
    """Revoke every session of the authenticated account, and no others."""

    @classmethod
    def setUpTestData(cls):
        """Create two independent accounts to verify revocation isolation."""
        cls.user = User.objects.create_user(
            username="sample_user",
            email="sample@example.test",
            password="Ab1234",
        )
        User.objects.create_user(
            username="other_user",
            email="other@example.test",
            password="Ab1234",
        )

    def setUp(self):
        """Start each test with valid access and refresh cookies."""
        self.client = self.login_client("sample_user")
        self.access = self.client.cookies["access_token"].value
        self.refresh_token = self.client.cookies["refresh_token"].value

    def login_client(self, username):
        """Create a browser session through the real login endpoint."""
        client = APIClient()
        client.credentials(HTTP_ORIGIN=ORIGIN)
        response = client.post(
            "/api/login/",
            {
                "username": username,
                "password": "Ab1234",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        return client

    def logout(self):
        """Match the frontend's JSON header with an empty request body."""
        return self.client.generic(
            "POST", "/api/logout/", content_type="application/json"
        )

    def test_logout_response_cookie_deletion_and_old_token_replay(self):
        """Clear the original cookie paths and reject both saved tokens."""
        response = self.logout()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "detail": (
                    "Log-Out successfully! All Tokens will be deleted. "
                    "Refresh token is now invalid."
                )
            },
        )
        self.assertEqual(response["Cache-Control"], "no-store")
        for name in ("access_token", "refresh_token"):
            with self.subTest(cookie=name):
                cookie = response.cookies[name]
                self.assertEqual(cookie.value, "")
                self.assertEqual(cookie["max-age"], 0)
                self.assertEqual(cookie["path"], "/api/")
                self.assertEqual(cookie["domain"], "")
                self.assertEqual(cookie["samesite"], "Lax")
        self.user.refresh_from_db()
        self.assertEqual(self.user.auth_version, 1)
        self.assertEqual(BlacklistedToken.objects.count(), 1)
        self.client.cookies["access_token"] = self.access
        self.client.cookies["refresh_token"] = self.refresh_token
        self.assertEqual(self.client.get("/api/probe/").status_code, 401)
        self.assertEqual(
            self.client.post(
                "/api/token/refresh/", {}, format="json"
            ).status_code,
            401,
        )
        self.assertEqual(self.logout().status_code, 401)

    def test_all_own_sessions_are_revoked_but_other_account_survives(self):
        """Limit account-wide revocation to the authenticated user."""
        second = self.login_client("sample_user")
        other = self.login_client("other_user")
        self.client.cookies["refresh_token"] = other.cookies[
            "refresh_token"
        ].value
        self.assertEqual(self.logout().status_code, 200)
        self.assertEqual(second.get("/api/probe/").status_code, 401)
        self.assertEqual(
            second.post("/api/token/refresh/", {}, format="json").status_code,
            401,
        )
        self.assertEqual(BlacklistedToken.objects.count(), 2)
        self.assertEqual(other.get("/api/probe/").status_code, 200)
        self.assertEqual(
            other.post("/api/token/refresh/", {}, format="json").status_code,
            200,
        )
        fresh = self.login_client("sample_user")
        self.assertEqual(fresh.get("/api/probe/").status_code, 200)
        self.assertEqual(
            fresh.post("/api/token/refresh/", {}, format="json").status_code,
            200,
        )

    def test_refresh_cookie_allows_logout_after_access_expiry(self):
        """Compensate for the frontend not refreshing before logout."""
        expired = AccessToken(self.access)
        expired.set_exp(lifetime=timedelta(seconds=-1))
        self.client.cookies["access_token"] = str(expired)
        self.assertEqual(self.logout().status_code, 200)
        self.assertEqual(BlacklistedToken.objects.count(), 1)

    def test_missing_access_cookie_allows_refresh_authenticated_logout(self):
        """Allow logout after the browser removes an expired access cookie."""
        self.client.cookies.pop("access_token")
        self.assertEqual(self.logout().status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.auth_version, 1)

    def test_access_alone_is_sufficient_and_existing_blacklist_is_safe(self):
        """Do not require refresh and tolerate already blacklisted records."""
        RefreshToken(self.refresh_token).blacklist()
        self.client.cookies.pop("refresh_token")
        self.assertEqual(
            self.client.post("/api/logout/", {}, format="json").status_code,
            200,
        )
        self.assertEqual(BlacklistedToken.objects.count(), 1)

    def test_unauthenticated_or_foreign_origin_cannot_revoke_sessions(self):
        """Require valid cookies and a trusted source before any mutation."""
        self.client.credentials(HTTP_ORIGIN="http://127.0.0.1:5501")
        self.assertEqual(self.logout().status_code, 403)
        self.client.credentials(HTTP_ORIGIN=ORIGIN)
        self.assertEqual(self.client.get("/api/logout/").status_code, 405)
        self.client.cookies.clear()
        self.assertEqual(self.logout().status_code, 401)
        self.user.refresh_from_db()
        self.assertEqual(self.user.auth_version, 0)
        self.assertFalse(BlacklistedToken.objects.exists())

    def test_database_failure_rolls_back_revocation(self):
        """Keep the counter and blacklist consistent if persistence fails."""
        target = (
            "auth_app.services.tokens.BlacklistedToken.objects.get_or_create"
        )
        with patch(target, side_effect=DatabaseError("test failure")):
            with self.assertRaises(DatabaseError):
                self.logout()
        self.user.refresh_from_db()
        self.assertEqual(self.user.auth_version, 0)
        self.assertFalse(BlacklistedToken.objects.exists())
        self.assertEqual(self.client.get("/api/probe/").status_code, 200)

    def test_refresh_finishing_after_logout_cannot_restore_session(self):
        """Reject tokens from a refresh that overlaps with logout."""
        logout_client = APIClient()
        logout_client.credentials(HTTP_ORIGIN=ORIGIN)
        logout_client.cookies["access_token"] = self.access

        def finish_after_logout(response, tokens):
            """Log out before the pending refresh response sets its cookie."""
            self.assertEqual(
                logout_client.post(
                    "/api/logout/", {}, format="json"
                ).status_code,
                200,
            )
            set_auth_cookies(response, tokens)

        with patch(
            "auth_app.api.views.set_auth_cookies",
            side_effect=finish_after_logout,
        ):
            response = self.client.post(
                "/api/token/refresh/", {}, format="json"
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get("/api/probe/").status_code, 401)
        self.assertEqual(
            self.client.post(
                "/api/token/refresh/", {}, format="json"
            ).status_code,
            401,
        )
