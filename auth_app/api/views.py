"""Handle public account registration and login requests."""

from rest_framework import generics, status
from rest_framework.parsers import JSONParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from auth_app.services.tokens import create_token_pair, set_auth_cookies

from .serializers import (
    AccountSummarySerializer,
    LoginSerializer,
    RegistrationSerializer,
)


class RegisterView(generics.GenericAPIView):
    """Create an account without authenticating or issuing tokens."""

    serializer_class = RegistrationSerializer
    permission_classes = [AllowAny]
    authentication_classes = []
    parser_classes = [JSONParser]

    def post(self, request):
        """Validate registration data and return the documented message."""
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(
            {"detail": "User created successfully!"},
            status=status.HTTP_201_CREATED,
        )


class LoginView(generics.GenericAPIView):
    """Issue authentication cookies after validating credentials."""

    serializer_class = LoginSerializer
    permission_classes = [AllowAny]
    authentication_classes = []
    parser_classes = [JSONParser]

    def get_authenticate_header(self, request):
        """Preserve HTTP 401 for invalid credentials on this public view."""
        return 'Bearer realm="api"'

    def post(self, request):
        """Return the documented account fields and set both JWT cookies."""
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data["user"]
        tokens = create_token_pair(user)
        response = Response(
            {
                "detail": "Login successfully!",
                "user": AccountSummarySerializer(user).data,
            }
        )
        set_auth_cookies(response, tokens)
        return response
