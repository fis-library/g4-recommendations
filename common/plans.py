"""
Planes y límites (dummy de SPACE).

El plan llega en la cabecera ``X-Plan`` (BASIC, MEDIUM o ADVANCED; si falta, ``DEFAULT_PLAN``).
Los límites y features de cada plan están en ``settings.PLAN_LIMITS``.
Más adelante: el plan vendrá del JWT o de SPACE (tema pendiente para la reunión).
"""

from datetime import date

from django.conf import settings
from django.utils import timezone
from rest_framework import status

from common.exceptions import ApiError

PLAN_HEADER = "X-Plan"


def get_plan(request):
    """Plan del usuario de la petición. 400 si la cabecera trae un plan que no existe."""
    plan = request.headers.get(PLAN_HEADER, "").strip().upper() or settings.DEFAULT_PLAN
    if plan not in settings.PLAN_LIMITS:
        raise ApiError(
            status.HTTP_400_BAD_REQUEST,
            "VALIDATION_ERROR",
            "Datos no válidos.",
            fields={PLAN_HEADER: [f"Plan desconocido. Usa uno de: {', '.join(settings.PLAN_ORDER)}."]},
        )
    return plan


def get_plan_limits(request):
    return settings.PLAN_LIMITS[get_plan(request)]


def get_limit(request, name):
    """Valor de un límite o feature (``maxReviewsPerMonth``, ``reviewsExport``...)."""
    return get_plan_limits(request)[name]


def next_renewal_date(today=None):
    """Día 1 del mes siguiente: cuándo se reinician los contadores mensuales."""
    today = today or timezone.now().date()
    if today.month == 12:
        return date(today.year + 1, 1, 1)
    return date(today.year, today.month + 1, 1)


def require_feature(request, feature, label):
    """Lanza 403 FEATURE_NOT_IN_PLAN si el plan no incluye ``feature``."""
    if not get_limit(request, feature):
        plans = [p for p in settings.PLAN_ORDER if settings.PLAN_LIMITS[p].get(feature)]
        where = " y ".join(plans) if plans else "ningún plan"
        raise ApiError(
            status.HTTP_403_FORBIDDEN,
            "FEATURE_NOT_IN_PLAN",
            f"{label} está disponible en {where}.",
            feature=feature,
        )


def usage_limit_exceeded(limit, value, message):
    """Error 403 USAGE_LIMIT_EXCEEDED con el formato de las convenciones."""
    return ApiError(
        status.HTTP_403_FORBIDDEN,
        "USAGE_LIMIT_EXCEEDED",
        message,
        limit=limit,
        value=value,
        renewsAt=next_renewal_date().isoformat(),
    )
