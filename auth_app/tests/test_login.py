"""Exercise login, protected requests and browser origin checks."""

from datetime import timedelta

from django.test import override_settings
from django.urls import include, path
from rest_framework.response import Response
from rest_framework.test import APITestCase
from rest_framework.views import APIView
from rest_framework_simplejwt.token_blacklist.models import OutstandingToken
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from auth_app.models import User

ORIGIN = "http://127.0.0.1:5500"


class ProtectedProbe(APIView):
    """Expose the default authentication only inside the test URLconf."""

    def get(self, request):
        """Return the authenticated account identifier."""
        return Response({"id": request.user.pk})


urlpatterns = [
    path("api/", include("auth_app.api.urls")),
    path("api/probe/", ProtectedProbe.as_view()),
]


@override_settings(CORS_ALLOWED_ORIGINS=[ORIGIN], ROOT_URLCONF=__name__)
class LoginTests(APITestCase):
    """Verify cookies and access control without external services."""

    @classmethod
    def setUpTestData(cls):
        """Create an account with a frontend-compatible password."""
        cls.user = User.objects.create_user(
            username="sample_user",
            email="sample@example.test",
            password="Ab1234",
        )

    def setUp(self):
        """Send the same origin header as the provided browser frontend."""
        self.client.credentials(HTTP_ORIGIN=ORIGIN)
        self.payload = {"username": "sample_user", "password": "Ab1234"}

    def login(self):
        """Post a valid login request and retain cookies in the client."""
        return self.client.post("/api/login/", self.payload, format="json")

    def test_login_response_cookies_and_registered_refresh_token(self):
        """Issue usable tokens without including credentials in JSON."""
        response = self.login()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "detail": "Login successfully!",
                "user": {
                    "id": self.user.pk,
                    "username": "sample_user",
                    "email": "sample@example.test",
                },
            },
        )
        self.assertEqual(response["Cache-Control"], "no-store")
        for name, lifetime in (
            ("access_token", 900),
            ("refresh_token", 86400),
        ):
            with self.subTest(cookie=name):
                cookie = response.cookies[name]
                self.assertTrue(cookie["httponly"])
                self.assertFalse(cookie["secure"])
                self.assertEqual(cookie["samesite"], "Lax")
                self.assertEqual(cookie["path"], "/api/")
                self.assertEqual(cookie["domain"], "")
                self.assertEqual(cookie["max-age"], lifetime)
        refresh = RefreshToken(response.cookies["refresh_token"].value)
        self.assertEqual(refresh["auth_version"], 0)
        self.assertEqual(OutstandingToken.objects.get().token, str(refresh))
        self.assertEqual(
            self.client.get("/api/probe/").json(), {"id": self.user.pk}
        )

    def test_invalid_credentials_and_inactive_accounts_are_generic(self):
        """Avoid revealing whether a username exists or is disabled."""
        cases = (
            ("unknown", "Ab1234", True),
            ("sample_user", "wrong", True),
            ("sample_user", "Ab1234", False),
        )
        for username, password, active in cases:
            with self.subTest(username=username, active=active):
                User.objects.filter(pk=self.user.pk).update(is_active=active)
                self.payload = {"username": username, "password": password}
                response = self.login()
                self.assertEqual(response.status_code, 401)
                self.assertEqual(
                    response.json(),
                    {"detail": "Invalid username or password."},
                )
                self.assertFalse(response.cookies)
        self.assertFalse(OutstandingToken.objects.exists())

    def test_login_ignores_stale_cookies(self):
        """Allow a new login after previously issued tokens become invalid."""
        self.client.cookies["access_token"] = "expired-or-invalid"
        self.client.cookies["refresh_token"] = "expired-or-invalid"
        self.assertEqual(self.login().status_code, 200)

    def test_invalid_payloads_and_methods(self):
        """Reject missing fields, malformed JSON and unsupported methods."""
        for payload in (
            {},
            {"username": "sample_user"},
            {"username": "sample_user", "password": ""},
        ):
            with self.subTest(payload=payload):
                self.payload = payload
                self.assertEqual(self.login().status_code, 400)
        response = self.client.post(
            "/api/login/", "{", content_type="application/json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.client.get("/api/login/").status_code, 405)

    def test_missing_invalid_expired_and_wrong_type_access_tokens(self):
        """Require a signed, unexpired access cookie for protected routes."""
        self.assertEqual(self.client.get("/api/probe/").status_code, 401)
        response = self.login()
        access = AccessToken(response.cookies["access_token"].value)
        access.set_exp(lifetime=timedelta(seconds=-1))
        for value in (
            "invalid",
            str(access),
            response.cookies["refresh_token"].value,
        ):
            with self.subTest(token_type=value[:8]):
                self.client.cookies["access_token"] = value
                self.assertEqual(
                    self.client.get("/api/probe/").status_code, 401
                )
        self.client.cookies.clear()
        self.client.credentials(
            HTTP_AUTHORIZATION="Bearer "
            + response.cookies["access_token"].value
        )
        self.assertEqual(self.client.get("/api/probe/").status_code, 401)

    def test_changed_account_state_invalidates_access(self):
        """Reject tokens after revocation, deactivation or password changes."""
        self.login()
        for changes in (
            {"auth_version": 1},
            {"auth_version": 0, "is_active": False},
            {"is_active": True, "password": "!unusable"},
        ):
            with self.subTest(changes=changes):
                User.objects.filter(pk=self.user.pk).update(**changes)
                self.assertEqual(
                    self.client.get("/api/probe/").status_code, 401
                )
        self.user.delete()
        self.assertEqual(self.client.get("/api/probe/").status_code, 401)

    def test_invalid_claims_and_signature_are_rejected(self):
        """Reject malformed identities and revocation claims without errors."""
        raw = self.login().cookies["access_token"].value
        changes = (
            {"user_id": "invalid"},
            {"user_id": None},
            {"auth_version": None},
            {"auth_version": "0"},
        )
        for change in changes:
            with self.subTest(change=change):
                token = AccessToken(raw)
                token.payload.update(change)
                self.client.cookies["access_token"] = str(token)
                self.assertEqual(
                    self.client.get("/api/probe/").status_code, 401
                )
        header, payload, signature = raw.split(".")
        signature = ("A" if signature[0] != "A" else "B") + signature[1:]
        self.client.cookies["access_token"] = ".".join(
            (header, payload, signature)
        )
        self.assertEqual(self.client.get("/api/probe/").status_code, 401)
