"""Restrict individual quiz access to its owner."""

from rest_framework.permissions import BasePermission


class IsOwner(BasePermission):
    """Require quiz ownership even for staff and superusers."""

    def has_object_permission(self, request, view, obj):
        """Compare the authenticated account with the quiz owner."""
        return obj.owner_id == request.user.pk
