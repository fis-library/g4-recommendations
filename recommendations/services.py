"""
Lógica de negocio del micro de Recomendaciones.

Hecho:

- Pedir lote (FREQ-001): límite mensual (PREQ-001), tamaño según plan (PREQ-002), un solo
  lote en curso por usuario.
- Completar el lote pasados ``settings.BATCH_DELAY_SECONDS`` (mock del cálculo en segundo
  plano) y publicar ``recommendation.batch.ready``. No hay worker: el lote se completa la
  primera vez que alguien lo consulta pasado ese tiempo (``complete_due_batches``).
- Consultar mis lotes y el detalle de uno (FREQ-002) y el uso del mes.
- Recálculo automático (FREQ-010): lotes SCHEDULED para MEDIUM y ADVANCED.
- Preferencias (FREQ-007, PREQ-004) y borrado del perfil de gustos al desactivar la personalización.
- Mis recomendaciones: listado con filtros, detalle con motivo, responder (ACCEPTED hace el
  POST mock a la wishlist de Biblioteca) y eliminar (FREQ-003 a FREQ-006).

Los eventos entrantes (FREQ-011, FREQ-013) están en ``event_handlers.py``.
"""

import logging
from datetime import datetime, timedelta, timezone as dt_timezone

from django.conf import settings
from django.utils import timezone
from rest_framework import status

from common.events import publish
from common.exceptions import ApiError
from common.mock_data import get_book, users as mock_users
from common.plans import get_limit, get_plan, next_renewal_date, usage_limit_exceeded
from recommendations import engine
from recommendations.models import Preferences, Recommendation, RecommendationBatch, UserSignal

logger = logging.getLogger("mocks")

BATCH_LIMIT = "maxRecommendationBatches"
BATCH_SIZE = "recommendationBatchSize"

# Estados con los que el usuario puede responder a una recomendación (FREQ-005)
RESPONSE_STATUSES = (
    Recommendation.Status.ACCEPTED,
    Recommendation.Status.DISMISSED,
    Recommendation.Status.NOT_INTERESTED,
)


# Uso mensual (PREQ-001)
#
# TODO(SPHERE): la limitación mensual es provisional y hay que cambiar la lógica para que
# funcione con SPHERE. Ahora el micro cuenta él mismo los lotes del mes en Mongo
# (``batches_used_this_month``), lee el máximo de ``settings.PLAN_LIMITS`` según la cabecera
# ``X-Plan`` y calcula ``renewsAt`` como el día 1 del mes siguiente. Con SPHERE, el plan, el
# máximo, el uso consumido y la fecha de renovación deben venir de SPHERE: comprobar el límite
# antes de crear el lote, notificar el consumo al crearlo (los SCHEDULED no consumen) y servir
# ``/recommendation-usage/me`` con sus datos. Afecta a ``request_batch`` y ``monthly_usage``.


def month_start(now=None):
    """Día 1 del mes actual a las 00:00 UTC: desde cuándo cuentan los lotes del mes."""
    now = now or timezone.now()
    return datetime(now.year, now.month, 1, tzinfo=dt_timezone.utc)


def batches_used_this_month(user_id):
    """Lotes pedidos por el usuario este mes. Los SCHEDULED (FREQ-010) no consumen."""
    return RecommendationBatch.objects.filter(
        user_id=user_id,
        origin=RecommendationBatch.Origin.USER,
        created_at__gte=month_start(),
    ).count()


# Cálculo en segundo plano (mock)


def _batch_delay():
    return timedelta(seconds=settings.BATCH_DELAY_SECONDS)


def complete_batch(batch):
    """
    Pasa el lote a DONE, crea sus recomendaciones y publica ``recommendation.batch.ready``.

    El cambio de estado se hace con un ``update`` condicionado a PENDING, para que dos
    peticiones a la vez no lo completen dos veces. Devuelve True si lo ha completado esta llamada.
    """
    finished_at = batch.created_at + _batch_delay()
    claimed = RecommendationBatch.objects.filter(
        pk=batch.pk, status=RecommendationBatch.Status.PENDING
    ).update(status=RecommendationBatch.Status.DONE, finished_at=finished_at)
    if not claimed:
        return False

    recommendations = create_recommendations(batch, finished_at)
    batch.status = RecommendationBatch.Status.DONE
    batch.finished_at = finished_at

    publish(
        "recommendation.batch.ready",
        {
            "batchId": batch.id,
            "userId": batch.user_id,
            "origin": batch.origin,
            "strategy": batch.strategy,
            "count": len(recommendations),
        },
    )
    return True


def create_recommendations(batch, created_at):
    """Crea las recomendaciones del lote con el motor (sin cambiar su estado ni publicar nada)."""
    candidates = engine.build_candidates(batch.user_id, batch.strategy, batch.size)
    return Recommendation.objects.bulk_create(
        [
            Recommendation(
                batch=batch,
                user_id=batch.user_id,
                book_id=c.book_id,
                score=c.score,
                reason_text=c.reason_text,
                reason_book_id=c.reason_book_id,
                reason_genre=c.reason_genre,
                created_at=created_at,
            )
            for c in candidates
        ]
    )


def complete_due_batches(user_id=None):
    """Completa los lotes PENDING que ya han cumplido ``BATCH_DELAY_SECONDS`` (de un usuario o todos)."""
    due = RecommendationBatch.objects.filter(
        status=RecommendationBatch.Status.PENDING,
        created_at__lte=timezone.now() - _batch_delay(),
    )
    if user_id is not None:
        due = due.filter(user_id=user_id)
    return sum(complete_batch(batch) for batch in due)


# Pedir lote (FREQ-001)


def get_batch_in_progress(user_id):
    return RecommendationBatch.objects.filter(
        user_id=user_id, status=RecommendationBatch.Status.PENDING
    ).first()


def request_batch(request):
    """Crea un lote PENDING pedido por el usuario. 409 si ya hay uno en curso, 403 si no le quedan."""
    user_id = request.user.id
    complete_due_batches(user_id)

    in_progress = get_batch_in_progress(user_id)
    if in_progress:
        raise ApiError(
            status.HTTP_409_CONFLICT,
            "BATCH_IN_PROGRESS",
            "Ya estamos preparando un lote de recomendaciones.",
            batchId=in_progress.id,
        )

    # TODO(SPHERE): sustituir este conteo local por la comprobación del límite en SPHERE
    # (ver «Uso mensual» arriba).
    max_batches = get_limit(request, BATCH_LIMIT)
    if batches_used_this_month(user_id) >= max_batches:
        raise usage_limit_exceeded(
            BATCH_LIMIT,
            max_batches,
            f"Has pedido los {max_batches} lotes de recomendaciones de este mes.",
        )

    return RecommendationBatch.objects.create(
        user_id=user_id,
        size=get_limit(request, BATCH_SIZE),
        origin=RecommendationBatch.Origin.USER,
        strategy=engine.choose_strategy(user_id),
    )


# Recálculo automático (FREQ-010, PREQ-006)


def recalculate_scheduled():
    """
    Crea un lote SCHEDULED para cada usuario cuyo plan incluye recálculo automático
    (MEDIUM semanal, ADVANCED diario). No consume el límite mensual (FREQ-010). Se salta a los
    usuarios que ya tienen un lote en curso (solo uno a la vez, FREQ-001).

    En la dummy se lanza a mano con POST /dev/recalculate, para todos los usuarios de
    ``users.json`` con su campo ``plan``, sin mirar la frecuencia. Futuro: tarea programada
    (diaria y semanal) y plan de cada usuario sacado de SPHERE.
    """
    complete_due_batches()
    created, skipped = [], []
    for user in mock_users().values():
        plan = user.get("plan", settings.DEFAULT_PLAN)
        limits = settings.PLAN_LIMITS[plan]
        if not limits["autoRecalculation"]:
            continue
        in_progress = get_batch_in_progress(user["id"])
        if in_progress:
            skipped.append({"user_id": user["id"], "reason": "BATCH_IN_PROGRESS", "batch_id": in_progress.id})
            continue
        batch = RecommendationBatch.objects.create(
            user_id=user["id"],
            size=limits[BATCH_SIZE],
            origin=RecommendationBatch.Origin.SCHEDULED,
            strategy=engine.choose_strategy(user["id"]),
        )
        created.append({"batch_id": batch.id, "user_id": user["id"], "plan": plan, "size": batch.size})
    return {"created": created, "skipped": skipped}


# Consultar lotes (FREQ-002)


def list_batches(user_id):
    """Lotes del usuario, el más reciente primero (completando antes los que ya toquen)."""
    complete_due_batches(user_id)
    return RecommendationBatch.objects.filter(user_id=user_id).order_by("-created_at")


def get_batch(user_id, batch_id):
    """Lote del usuario. 404 BATCH_NOT_FOUND si no existe o es de otro usuario."""
    complete_due_batches(user_id)
    batch = RecommendationBatch.objects.filter(pk=batch_id, user_id=user_id).first()
    if batch is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "BATCH_NOT_FOUND", "El lote no existe.")
    return batch


# Uso del mes (FREQ-001, PREQ-001).
# TODO(SPHERE): estos datos deben salir de SPHERE, no del conteo local (ver «Uso mensual» arriba).


def monthly_usage(request):
    return {
        "plan": get_plan(request),
        "limit": BATCH_LIMIT,
        "used": batches_used_this_month(request.user.id),
        "max": get_limit(request, BATCH_LIMIT),
        "batch_size": get_limit(request, BATCH_SIZE),
        "renews_at": next_renewal_date(),
    }


# --- Preferencias (FREQ-007) ---

DEFAULT_PREFERENCES = {
    "personalization_enabled": True,
    "liked_genres": [],
    "excluded_genres": [],
    "languages": [],
    "updated_at": None,
}


def _preferences_dict(prefs):
    return {
        "personalization_enabled": prefs.personalization_enabled,
        "liked_genres": list(prefs.liked_genres or []),
        "excluded_genres": list(prefs.excluded_genres or []),
        "languages": list(prefs.languages or []),
        "updated_at": prefs.updated_at,
    }


def get_preferences(user):
    """Preferencias guardadas o, si nunca las guardó, los valores por defecto."""
    prefs = Preferences.objects.filter(user_id=user.id).first()
    return _preferences_dict(prefs) if prefs else dict(DEFAULT_PREFERENCES)


def uses_plan_preferences(data):
    """True si la petición usa algo que exige recommendationPreferences (géneros o idiomas)."""
    return bool(data["liked_genres"] or data["excluded_genres"] or data["languages"])


def save_preferences(user, data):
    """Guarda (reemplaza) las preferencias. Desactivar la personalización borra el perfil de gustos."""
    prefs, _ = Preferences.objects.update_or_create(
        user_id=user.id,
        defaults=data,
    )
    if not data["personalization_enabled"]:
        deleted, _ = UserSignal.objects.filter(user_id=user.id).delete()
        logger.info("personalización desactivada para %s: %s señales borradas", user.id, deleted)
    return _preferences_dict(prefs)


# --- Mis recomendaciones (FREQ-003 a FREQ-006) ---


def recommendation_not_found():
    return ApiError(status.HTTP_404_NOT_FOUND, "RECOMMENDATION_NOT_FOUND", "La recomendación no existe.")


def latest_batch_id(user):
    """Último lote terminado del usuario (por defecto se muestran sus recomendaciones)."""
    complete_due_batches(user.id)
    batch = (
        RecommendationBatch.objects.filter(user_id=user.id, status=RecommendationBatch.Status.DONE)
        .order_by("-created_at").first()
    )
    return batch.pk if batch else None


def list_recommendations(user, status_filter=None, batch_id=None, genre=None, language=None):
    """
    Recomendaciones del usuario (lista, ya filtrada, para paginar), de mayor a menor afinidad.
    Sin lotes: lista vacía (el frontend pide /trending).
    """
    batch_id = batch_id or latest_batch_id(user)
    if batch_id is None:
        return []
    queryset = Recommendation.objects.filter(user_id=user.id, batch_id=batch_id)
    if status_filter:
        queryset = queryset.filter(status=status_filter)
    recommendations = list(queryset.order_by("-score", "book_id"))

    if genre or language:
        def matches(rec):
            card = engine.book_card(rec.book_id) or {}
            if genre and genre.casefold() not in {g.casefold() for g in card.get("genres", [])}:
                return False
            return not (language and card.get("language") != language)
        recommendations = [rec for rec in recommendations if matches(rec)]
    return recommendations


def get_recommendation(user, rec_id):
    rec = Recommendation.objects.filter(pk=rec_id, user_id=user.id).first()
    if rec is None:
        raise recommendation_not_found()
    return rec


def recommendation_dict(rec, request):
    """Representación de la API. El motivo solo se ve en ADVANCED (PREQ-003); si no, reasonLocked."""
    explanations = bool(get_limit(request, "recommendationExplanations"))
    reason = None
    if explanations and rec.reason_text:
        reason = {
            "text": rec.reason_text,
            "based_on_book_id": rec.reason_book_id or None,
            "based_on_genre": rec.reason_genre or None,
        }
    book = get_book(rec.book_id)
    return {
        "id": rec.pk,
        "batch_id": rec.batch_id,
        "book_id": rec.book_id,
        "book": engine.book_card(rec.book_id),  # futuro: Catálogo o el componente de G1
        "score": rec.score,
        "average_rating": engine.average_rating(book) if book else None,  # futuro: Reseñas
        "status": rec.status,
        "reason": reason,
        "reason_locked": not explanations,
        "created_at": rec.created_at,
        "responded_at": rec.responded_at,
    }


def add_to_wishlist(user, book_id):
    """
    POST a la wishlist de Biblioteca (G5). Mock: se escribe en el log.
    ``settings.WISHLIST_FAILURE_BOOK_ID`` simula que Biblioteca no responde (503).
    """
    if book_id == settings.WISHLIST_FAILURE_BOOK_ID:
        logger.warning("POST wishlist %s %s: Biblioteca no responde (simulado)", user.id, book_id)
        raise ApiError(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "DEPENDENCY_UNAVAILABLE",
            "Biblioteca no responde. La recomendación sigue pendiente; inténtalo más tarde.",
            dependency="library",
        )
    logger.info("POST wishlist %s %s: añadido (simulado)", user.id, book_id)


def respond(user, rec_id, new_status):
    """Responde a una recomendación pendiente (FREQ-005). ACCEPTED la añade a la wishlist."""
    rec = get_recommendation(user, rec_id)
    if rec.status != Recommendation.Status.PENDING:
        raise ApiError(status.HTTP_409_CONFLICT, "ALREADY_RESPONDED", "Ya has respondido a esta recomendación.",
                       currentStatus=rec.status)

    if new_status == Recommendation.Status.ACCEPTED:
        add_to_wishlist(user, rec.book_id)  # si falla, 503 y la recomendación sigue PENDING

    now = timezone.now()
    # Solo se actualiza si sigue PENDING (dos respuestas a la vez: gana la primera)
    updated = Recommendation.objects.filter(pk=rec.pk, status=Recommendation.Status.PENDING).update(
        status=new_status, responded_at=now
    )
    if not updated:
        raise ApiError(status.HTTP_409_CONFLICT, "ALREADY_RESPONDED", "Ya has respondido a esta recomendación.")
    rec.status, rec.responded_at = new_status, now
    return rec


def delete_recommendation(user, rec_id):
    get_recommendation(user, rec_id).delete()
