"""Verify browser request origins for state-changing API calls."""

from urllib.parse import urlsplit

from django.conf import settings
from django.http import JsonResponse

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def source_origin(request):
    """Prefer Origin and use Referer only when Origin is absent."""
    if "Origin" in request.headers:
        return request.headers["Origin"]
    try:
        referer = urlsplit(request.headers.get("Referer", ""))
    except ValueError:
        return ""
    return f"{referer.scheme}://{referer.netloc}" if referer.netloc else ""


class ApiOriginMiddleware:
    """Require an explicitly trusted source for unsafe API requests."""

    def __init__(self, get_response):
        """Store the next middleware handler."""
        self.get_response = get_response

    def __call__(self, request):
        """Reject missing or foreign origins without changing admin CSRF."""
        if (
            request.path.startswith("/api/")
            and request.method not in SAFE_METHODS
        ):
            origin = source_origin(request)
            if (
                not origin
                or origin == "null"
                or origin not in settings.CORS_ALLOWED_ORIGINS
            ):
                return JsonResponse(
                    {"detail": "Untrusted request origin."}, status=403
                )
        return self.get_response(request)
