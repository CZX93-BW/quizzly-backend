"""Test account persistence and credentials."""

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase


class UserModelTests(TestCase):
    """Check the custom user contract independently of API endpoints."""

    def test_password_is_hashed_and_username_is_preserved(self):
        """Persist a usable password hash without changing the username."""
        user = get_user_model().objects.create_user(
            username="sample_user",
            email="sample@example.test",
            password="Example-Password-42!",
        )
        user.refresh_from_db()
        self.assertEqual(user.username, "sample_user")
        self.assertNotEqual(user.password, "Example-Password-42!")
        self.assertTrue(user.check_password("Example-Password-42!"))
        self.assertFalse(user.check_password("Different-Password-42!"))

    def test_duplicate_email_is_rejected_by_database(self):
        """Prevent separate accounts from storing the same email."""
        users = get_user_model().objects
        users.create_user(username="first", email="same@example.test")
        with self.assertRaises(IntegrityError), transaction.atomic():
            users.create_user(username="second", email="same@example.test")
        self.assertEqual(users.count(), 1)

    def test_new_account_has_initial_revocation_version(self):
        """Provide a persistent starting value for future token revocation."""
        user = get_user_model().objects.create_user(
            username="sample_user",
            email="sample@example.test",
        )
        user.refresh_from_db()
        self.assertEqual(user.auth_version, 0)

    def test_superuser_can_access_admin(self):
        """Keep the standard admin login available with the custom model."""
        user = get_user_model().objects.create_superuser(
            username="admin_user",
            email="admin@example.test",
            password="Example-Admin-Password-42!",
        )
        self.assertTrue(
            self.client.login(
                username=user.username,
                password="Example-Admin-Password-42!",
            )
        )
        response = self.client.get("/admin/auth_app/user/")
        self.assertEqual(response.status_code, 200)
