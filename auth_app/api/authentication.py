"""Authenticate API requests with their designated token cookie."""

from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken


class CookieJWTAuthentication(JWTAuthentication):
    """Validate token signatures, account state and revocation versions."""

    cookie_name = "access_token"

    def authenticate(self, request):
        """Read the designated cookie; authorization headers are not used."""
        raw_token = request.COOKIES.get(self.cookie_name)
        if not raw_token:
            return None
        token = self.get_validated_token(raw_token)
        user = self.get_user(token)
        if (
            type(token.get("auth_version")) is not int
            or token["auth_version"] != user.auth_version
        ):
            raise AuthenticationFailed("Token is no longer valid.")
        return user, token

    def get_user(self, validated_token):
        """Reject malformed account identifiers as authentication failures."""
        try:
            return super().get_user(validated_token)
        except (ValueError, TypeError, OverflowError) as error:
            raise AuthenticationFailed(
                "Invalid authentication token."
            ) from error


class RefreshCookieAuthentication(CookieJWTAuthentication):
    """Authenticate refresh requests independently of the access cookie."""

    cookie_name = "refresh_token"

    def get_validated_token(self, raw_token):
        """Validate refresh type, expiry, signature and blacklist status."""
        try:
            return RefreshToken(raw_token)
        except (TokenError, KeyError) as error:
            raise AuthenticationFailed("Invalid refresh token.") from error


class LogoutCookieAuthentication(CookieJWTAuthentication):
    """Allow logout with valid access, falling back to valid refresh."""

    def authenticate(self, request):
        """Keep logout usable when the browser's access cookie has expired."""
        try:
            credentials = super().authenticate(request)
        except AuthenticationFailed:
            credentials = None
        return credentials or RefreshCookieAuthentication().authenticate(
            request
        )
