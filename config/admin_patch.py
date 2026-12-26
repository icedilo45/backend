
"""Restrict /admin/ to owners (superuser or role=owner). Staff use /staff/ only."""
from django.contrib import admin


_original = admin.site.has_permission


def has_permission(request):
    user = request.user
    if not user.is_active or not user.is_authenticated:
        return False
    if user.is_superuser or getattr(user, "role", None) == "owner":
        return True
    return False


admin.site.has_permission = has_permission