"""
Formato de error común a los micros de G4.

Toda respuesta de error tiene la forma ``{"code": "...", "message": "..."}`` y, según el caso,
campos extra (``fields`` en VALIDATION_ERROR, ``limit``/``value``/``renewsAt`` en
USAGE_LIMIT_EXCEEDED, ``feature`` en FEATURE_NOT_IN_PLAN, ``reviewId`` en un 409, ...).

En las vistas se lanza ``ApiError`` (o una de sus subclases) y el manejador la convierte.
"""

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.http import Http404
from rest_framework import exceptions, status
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler


class ApiError(exceptions.APIException):
    """Error de negocio con código propio: ``raise ApiError(404, "BOOK_NOT_FOUND", "...")``."""

    def __init__(self, status_code, code, message, **extra):
        self.status_code = status_code
        self.code = code
        self.message = message
        self.extra = extra
        super().__init__(detail=message, code=code)


class NotImplementedApiError(ApiError):
    """Endpoint del esqueleto todavía sin implementar."""

    def __init__(self, what="Este endpoint"):
        super().__init__(
            status.HTTP_501_NOT_IMPLEMENTED,
            "NOT_IMPLEMENTED",
            f"{what}: pendiente de implementar.",
        )


def _flatten_messages(detail):
    """Convierte el ``detail`` de DRF en ``{campo: [mensajes]}``."""
    if isinstance(detail, dict):
        return {
            key: [str(m) for m in (value if isinstance(value, list) else [value])]
            for key, value in detail.items()
        }
    if isinstance(detail, list):
        return {"nonFieldErrors": [str(m) for m in detail]}
    return {"nonFieldErrors": [str(detail)]}


# Excepción de DRF → (código, mensaje por defecto)
_DRF_CODES = [
    (exceptions.NotAuthenticated, "UNAUTHENTICATED", "Necesitas iniciar sesión."),
    (exceptions.AuthenticationFailed, "UNAUTHENTICATED", None),
    (exceptions.PermissionDenied, "FORBIDDEN", None),
    (exceptions.NotFound, "NOT_FOUND", "No encontrado."),
    (exceptions.MethodNotAllowed, "METHOD_NOT_ALLOWED", None),
    (exceptions.NotAcceptable, "NOT_ACCEPTABLE", None),
    (exceptions.UnsupportedMediaType, "UNSUPPORTED_MEDIA_TYPE", None),
    (exceptions.Throttled, "RATE_LIMITED", None),
    (exceptions.ParseError, "VALIDATION_ERROR", None),
]


def api_exception_handler(exc, context):
    if isinstance(exc, Http404):
        exc = exceptions.NotFound()
    elif isinstance(exc, DjangoPermissionDenied):
        exc = exceptions.PermissionDenied()

    response = drf_exception_handler(exc, context)
    if response is None:
        # Error no controlado: que Django lo trate (traza en DEBUG, 500 en producción).
        return None

    if isinstance(exc, ApiError):
        body = {"code": exc.code, "message": exc.message, **exc.extra}
    elif isinstance(exc, exceptions.ValidationError):
        body = {
            "code": "VALIDATION_ERROR",
            "message": "Datos no válidos.",
            "fields": _flatten_messages(exc.detail),
        }
    else:
        code, message = "ERROR", None
        for exc_class, exc_code, default_message in _DRF_CODES:
            if isinstance(exc, exc_class):
                code, message = exc_code, default_message
                break
        body = {"code": code, "message": message or str(exc.detail)}

    return Response(body, status=response.status_code, headers=_keep_headers(response))


def _keep_headers(response):
    # Conserva WWW-Authenticate, Allow, Retry-After...
    return {key: value for key, value in response.items() if key.lower() != "content-type"}
