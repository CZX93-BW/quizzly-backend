"""Test public account registration and the frontend password policy."""

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.test import SimpleTestCase, override_settings
from rest_framework.test import APITestCase


class PasswordPolicyTests(SimpleTestCase):
    """Match the password requirements enforced by the frontend."""

    def test_six_character_password_is_accepted(self):
        """Allow six characters with ASCII upper/lowercase and a digit."""
        validate_password("Ab1234")

    def test_missing_requirements_are_rejected(self):
        """Reject each missing requirement, Unicode digits and line breaks."""
        for password in (
            "Ab123",
            "abc123",
            "ABC123",
            "Abcdef",
            "Abcde١",
            "Ab12\n3",
            "Ab12\r3",
            "Ab12\u20283",
            "Ab12\u20293",
        ):
            with self.subTest(password=password):
                with self.assertRaises(ValidationError):
                    validate_password(password)


@override_settings(CORS_ALLOWED_ORIGINS=["http://127.0.0.1:5500"])
class RegistrationTests(APITestCase):
    """Verify the registration endpoint without external services."""

    def setUp(self):
        """Prepare a valid frontend-shaped registration payload."""
        self.client.credentials(HTTP_ORIGIN="http://127.0.0.1:5500")
        self.url = "/api/register/"
        self.payload = {
            "username": "sample_user",
            "email": "sample@example.test",
            "password": "Ab1234",
            "confirmed_password": "Ab1234",
        }

    def test_registers_user_with_exact_response_and_hashed_password(self):
        """Create an account without issuing tokens or exposing passwords."""
        response = self.client.post(self.url, self.payload, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            response.json(), {"detail": "User created successfully!"}
        )
        user = get_user_model().objects.get(username="sample_user")
        self.assertEqual(user.email, "sample@example.test")
        self.assertTrue(user.check_password("Ab1234"))
        self.assertNotEqual(user.password, "Ab1234")
        self.assertNotIn("access_token", response.cookies)
        self.assertNotIn("refresh_token", response.cookies)

    def test_requires_every_field(self):
        """Reject incomplete requests without creating accounts."""
        for field in self.payload:
            with self.subTest(field=field):
                payload = {k: v for k, v in self.payload.items() if k != field}
                response = self.client.post(self.url, payload, format="json")
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.json())
        self.assertEqual(get_user_model().objects.count(), 0)

    def test_rejects_invalid_fields(self):
        """Validate username length, email syntax and password requirements."""
        changes = (
            ("username", "ab"),
            ("username", "invalid username"),
            ("email", "not-an-email"),
            ("password", "abc123"),
            ("password", "ABC123"),
            ("password", "Abcdef"),
            ("password", "Ab123"),
            ("email", ""),
            ("username", ""),
            ("password", ""),
        )
        for field, value in changes:
            with self.subTest(field=field, value=value):
                response = self.client.post(
                    self.url,
                    {**self.payload, field: value},
                    format="json",
                )
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.json())
        self.assertEqual(get_user_model().objects.count(), 0)

    def test_rejects_mismatched_passwords(self):
        """Reject confirmation mismatches without persisting the user."""
        self.payload["confirmed_password"] = "Other123"
        response = self.client.post(self.url, self.payload, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("confirmed_password", response.json())
        self.assertEqual(get_user_model().objects.count(), 0)

    def test_rejects_duplicate_username(self):
        """Return a field error for an existing username."""
        get_user_model().objects.create_user(
            username="sample_user",
            email="existing@example.test",
        )
        response = self.client.post(self.url, self.payload, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("username", response.json())
        self.assertEqual(get_user_model().objects.count(), 1)

    def test_rejects_duplicate_email_ignoring_case(self):
        """Reject differently cased versions of an existing email."""
        get_user_model().objects.create_user(
            username="existing",
            email="Sample@Example.test",
        )
        response = self.client.post(self.url, self.payload, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("email", response.json())
        self.assertEqual(get_user_model().objects.count(), 1)

    def test_normalizes_email_and_ignores_privilege_fields(self):
        """Normalize account email and prevent privilege assignment."""
        payload = {
            **self.payload,
            "email": "NEW@EXAMPLE.TEST",
            "is_staff": True,
            "is_superuser": True,
            "auth_version": 8,
        }
        response = self.client.post(self.url, payload, format="json")
        self.assertEqual(response.status_code, 201)
        user = get_user_model().objects.get(username="sample_user")
        self.assertEqual(user.email, "new@example.test")
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertEqual(user.auth_version, 0)

    def test_registration_accepts_stale_auth_cookies(self):
        """Keep public registration independent of old browser credentials."""
        self.client.cookies["access_token"] = "invalid-old-token"
        response = self.client.post(self.url, self.payload, format="json")
        self.assertEqual(response.status_code, 201)

    def test_wrong_method_and_malformed_json(self):
        """Keep the endpoint POST-only and reject malformed JSON."""
        self.assertEqual(self.client.get(self.url).status_code, 405)
        response = self.client.post(
            self.url,
            '{"username":',
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(get_user_model().objects.count(), 0)

    def test_handles_uniqueness_race_without_server_error(self):
        """Convert an insert-time uniqueness conflict to a validation error."""
        with patch(
            "auth_app.services.accounts.User.objects.create_user",
            side_effect=IntegrityError("simulated uniqueness conflict"),
        ):
            response = self.client.post(self.url, self.payload, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json(),
            {
                "non_field_errors": ["Username or email already exists."],
            },
        )
        self.assertEqual(get_user_model().objects.count(), 0)
