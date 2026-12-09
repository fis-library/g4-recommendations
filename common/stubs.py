"""
Métodos de relleno para el esqueleto.

Cada endpoint del documento de requisitos está registrado y responde 501 NOT_IMPLEMENTED
(tras pasar autenticación y permisos). Para implementarlo, se sustituye el ``stub(...)`` por
un método normal::

    class ReviewListView(BaseAPIView):
        get = stub("Reseñas", "Lista reseñas", "FREQ-004, FREQ-006")   # antes
        def get(self, request): ...                                    # después
"""

from drf_spectacular.utils import OpenApiResponse, extend_schema

from common.exceptions import NotImplementedApiError
from common.serializers import ErrorSerializer


def stub(tag, summary, requirements=""):
    @extend_schema(
        tags=[tag],
        summary=summary,
        description=f"Requisitos: {requirements}. **Pendiente de implementar** (responde 501)."
        if requirements
        else "**Pendiente de implementar** (responde 501).",
        request=None,
        responses={501: OpenApiResponse(ErrorSerializer, description="Pendiente de implementar")},
    )
    def method(self, request, *args, **kwargs):
        raise NotImplementedApiError(summary)

    method.__name__ = "stub"
    return method
