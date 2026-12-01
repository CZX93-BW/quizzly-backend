"""Define account API routes."""

from django.urls import path

from .views import LoginView, RefreshView, RegisterView

app_name = "auth_app"
urlpatterns = [
    path("token/refresh/", RefreshView.as_view(), name="token_refresh"),
    path("login/", LoginView.as_view(), name="login"),
    path("register/", RegisterView.as_view(), name="register"),
]
