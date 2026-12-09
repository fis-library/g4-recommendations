"""Permisos dummy: usuario autenticado por token y rol admin por cabecera ``X-Role``."""

from rest_framework.permissions import BasePermission

ADMIN_ROLE_HEADER = "X-Role"


class IsAuthenticatedDummy(BasePermission):
    """Exige ``Authorization: Bearer dummy-<userId>`` (401 si falta)."""

    message = "Necesitas iniciar sesión."

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated)


class IsAdminRole(BasePermission):
    """Exige ``X-Role: admin`` (403 FORBIDDEN si falta). Moderación, FREQ-013."""

    message = "Solo administradores."

    def has_permission(self, request, view):
        return request.headers.get(ADMIN_ROLE_HEADER, "").lower() == "admin"
