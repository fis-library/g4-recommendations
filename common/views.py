"""Vista base de los micros y endpoints internos (/health, /ready)."""

from django.db import connection
from drf_spectacular.utils import extend_schema
from rest_framework import exceptions, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from common.permissions import IsAdminRole, IsAuthenticatedDummy


class BaseAPIView(APIView):
    """
    APIView con acceso por método.

    Por defecto todo exige token (``permission_classes``). Los métodos de ``public_methods``
    no lo exigen, aunque si llega un token se autentica igual (para ``myVote``, ``author=me``...).
    """

    permission_classes = [IsAuthenticatedDummy]
    public_methods = frozenset()

    def get_permissions(self):
        if self.request.method in self.public_methods:
            return [AllowAny()]
        return super().get_permissions()


class AdminAPIView(BaseAPIView):
    """Rutas de moderación: exigen ``X-Role: admin`` y responden 403 FORBIDDEN (no 401) si falta."""

    permission_classes = [IsAdminRole]

    def permission_denied(self, request, message=None, code=None):
        raise exceptions.PermissionDenied(detail=message)


class InternalAPIView(BaseAPIView):
    """Rutas internas (health, /dev/*): sin token."""

    authentication_classes = []
    permission_classes = [AllowAny]


@extend_schema(tags=["Interna"], summary="Liveness", responses={200: dict})
class HealthView(InternalAPIView):
    def get(self, request):
        return Response({"status": "ok"})


@extend_schema(tags=["Interna"], summary="Readiness (comprueba MongoDB)", responses={200: dict, 503: dict})
class ReadyView(InternalAPIView):
    def get(self, request):
        try:
            connection.ensure_connection()
            connection.database.command("ping")
        except Exception as exc:  # noqa: BLE001 - cualquier fallo de Mongo es "no listo"
            return Response(
                {"code": "DEPENDENCY_UNAVAILABLE", "message": f"MongoDB no responde: {exc.__class__.__name__}"},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return Response({"status": "ready", "database": "ok"})
