"""Issue, revoke and transport account authentication tokens."""

from django.db import transaction
from django.db.models import F
from rest_framework_simplejwt.token_blacklist.models import (
    BlacklistedToken,
    OutstandingToken,
)
from rest_framework_simplejwt.tokens import RefreshToken

from auth_app.models import User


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


@transaction.atomic
def revoke_account_tokens(user):
    """Invalidate all account tokens and blacklist its recorded refreshes."""
    User.objects.filter(pk=user.pk).update(auth_version=F("auth_version") + 1)
    for token in OutstandingToken.objects.filter(user=user):
        BlacklistedToken.objects.get_or_create(token=token)


def clear_auth_cookies(response):
    """Expire the same host-only cookie paths used during login."""
    for name in ("access_token", "refresh_token"):
        response.delete_cookie(name, path="/api/", samesite="Lax")
    response["Cache-Control"] = "no-store"
