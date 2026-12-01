"""Issue account-bound tokens and set local authentication cookies."""

from django.db import transaction
from rest_framework_simplejwt.token_blacklist.models import OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken


@transaction.atomic
def create_token_pair(user):
    """Record the revocation version in both tokens and the stored refresh."""
    refresh = RefreshToken.for_user(user)
    refresh["auth_version"] = user.auth_version
    OutstandingToken.objects.filter(jti=refresh["jti"]).update(
        token=str(refresh)
    )
    return {"access_token": refresh.access_token, "refresh_token": refresh}


def set_auth_cookies(response, tokens):
    """Set host-only HTTP cookies for the local API, without JSON tokens."""
    for name, token in tokens.items():
        response.set_cookie(
            name,
            str(token),
            max_age=token["exp"] - token["iat"],
            httponly=True,
            secure=False,
            samesite="Lax",
            path="/api/",
        )
    response["Cache-Control"] = "no-store"
