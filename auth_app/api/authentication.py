"""Authenticate API requests with the access-token cookie."""

from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication


class CookieJWTAuthentication(JWTAuthentication):
    """Validate token signatures, account state and revocation versions."""

    def authenticate(self, request):
        """Accept access cookies only; authorization headers are not used."""
        raw_token = request.COOKIES.get("access_token")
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
