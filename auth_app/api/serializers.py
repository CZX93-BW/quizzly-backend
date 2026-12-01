"""Validate public account registration data."""

from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.validators import UniqueValidator

from auth_app.models import User
from auth_app.services.accounts import create_account


class RegistrationSerializer(serializers.ModelSerializer):
    """Accept account fields without exposing permissions or credentials."""

    password = serializers.CharField(write_only=True, trim_whitespace=False)
    confirmed_password = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
    )
    email = serializers.EmailField(
        max_length=254,
        validators=[
            UniqueValidator(
                queryset=User.objects.all(),
                lookup="iexact",
                message="This email address is already registered.",
            )
        ],
    )

    class Meta:
        """Limit registration to the fields supplied by the frontend."""

        model = User
        fields = ["username", "password", "confirmed_password", "email"]
        extra_kwargs = {"username": {"min_length": 3}}

    def validate_email(self, value):
        """Use a consistent representation for account email addresses."""
        return value.lower()

    def validate_password(self, value):
        """Apply the shared Django password policy."""
        validate_password(value)
        return value

    def validate(self, attrs):
        """Require the password and confirmation to match exactly."""
        if attrs["password"] != attrs["confirmed_password"]:
            raise serializers.ValidationError(
                {"confirmed_password": "Passwords do not match."}
            )
        return attrs

    def create(self, validated_data):
        """Persist the account without storing the confirmation value."""
        validated_data.pop("confirmed_password")
        return create_account(validated_data)


class LoginSerializer(serializers.Serializer):
    """Validate credentials without applying registration password rules."""

    username = serializers.CharField(max_length=150)
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate(self, attrs):
        """Return the active account or a generic authentication error."""
        user = authenticate(request=self.context.get("request"), **attrs)
        if user is None or not user.is_active:
            raise AuthenticationFailed("Invalid username or password.")
        return {"user": user}


class AccountSummarySerializer(serializers.ModelSerializer):
    """Expose only the account fields required by the login response."""

    class Meta:
        """Keep the response field order explicit."""

        model = User
        fields = ["id", "username", "email"]
