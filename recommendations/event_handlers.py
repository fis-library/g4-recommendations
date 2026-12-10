"""
Eventos entrantes (Pub/Sub simulado): FREQ-011 (perfil de gustos) y FREQ-013 (usuario eliminado).

En la dummy llegan por ``POST /dev/events`` con ``{"type": ..., "data": {...}}``. Futuro: una
suscripción de Pub/Sub que llame a ``handle_event`` con cada mensaje.

| Evento                           | data                          | Efecto                              |
|----------------------------------|-------------------------------|-------------------------------------|
| review.created / review.updated  | userId, bookId, rating (1-5)  | guarda la señal RATING              |
| review.deleted                   | userId, bookId                | borra la señal RATING               |
| library.book.added               | userId, bookId, status?       | guarda la señal LIBRARY             |
| library.book.status.changed      | userId, bookId, status        | actualiza la señal LIBRARY          |
| progress.completed               | userId, bookId                | guarda la señal COMPLETED           |
| catalog.book.created / updated   | bookId                        | solo log (ver TODO(IREQ-005))       |
| catalog.book.deleted             | bookId                        | borra las señales de ese libro      |
| user.deleted                     | userId                        | borra lotes, recomendaciones,       |
|                                  |                               | preferencias y señales (FREQ-013)   |

Se aceptan campos extra en ``data`` (se ignoran), para no romper si el emisor añade alguno.
"""

import logging

from django.utils import timezone
from rest_framework import serializers

from recommendations.models import Preferences, Recommendation, RecommendationBatch, UserSignal

logger = logging.getLogger("events")

Kind = UserSignal.Kind


# Validación de ``data`` según el tipo


class _UserBookData(serializers.Serializer):
    user_id = serializers.CharField()
    book_id = serializers.CharField()


class _RatingData(_UserBookData):
    rating = serializers.IntegerField(min_value=1, max_value=5)


class _LibraryAddedData(_UserBookData):
    status = serializers.CharField(required=False, allow_blank=True, default="")


class _LibraryStatusData(_UserBookData):
    status = serializers.CharField()


class _BookData(serializers.Serializer):
    book_id = serializers.CharField()


class _UserData(serializers.Serializer):
    user_id = serializers.CharField()


# Handlers: reciben ``data`` ya validado (snake_case) y devuelven un dict con el resultado.


def _save_signal(event_type, data, kind, **values):
    UserSignal.objects.update_or_create(
        user_id=data["user_id"],
        book_id=data["book_id"],
        kind=kind,
        defaults={"source_event": event_type, "updated_at": timezone.now(), **values},
    )
    return {"result": "SIGNAL_SAVED", "kind": kind}


def _on_review_saved(event_type, data):
    return _save_signal(event_type, data, Kind.RATING, rating=data["rating"])


def _on_review_deleted(event_type, data):
    deleted, _ = UserSignal.objects.filter(
        user_id=data["user_id"], book_id=data["book_id"], kind=Kind.RATING
    ).delete()
    return {"result": "SIGNAL_DELETED", "kind": Kind.RATING, "deleted": deleted}


def _on_library_changed(event_type, data):
    return _save_signal(event_type, data, Kind.LIBRARY, library_status=data["status"])


def _on_progress_completed(event_type, data):
    return _save_signal(event_type, data, Kind.COMPLETED)


# TODO(IREQ-005): los eventos catalog.book.* no son señales del perfil de gustos: no hablan de
# ningún usuario, solo describen el libro (título, autores, géneros, idioma). Su sitio es el
# índice de libros a recomendar (IREQ-005, ``IndexedBook``), que todavía no existe: el motor lee
# el catálogo fijo de ``common/data/books.json``. Decisión provisional del equipo:
#   - catalog.book.created / updated: se aceptan (202) y solo se escriben en el log.
#   - catalog.book.deleted: además se borran las señales de ese libro, que sí guardamos.
# Cuando exista ``IndexedBook`` (y se decida si el índice es propio o compartido con Catálogo,
# tema pendiente de la reunión), estos handlers deben crear / actualizar / borrar el libro del
# índice, y el motor dejar de leer el JSON y no recomendar libros borrados.


def _on_catalog_book_changed(event_type, data):
    logger.info("received %s for %s: solo log, pendiente de IndexedBook (IREQ-005)", event_type, data["book_id"])
    return {"result": "LOGGED_ONLY"}


def _on_catalog_book_deleted(event_type, data):
    deleted, _ = UserSignal.objects.filter(book_id=data["book_id"]).delete()
    return {"result": "SIGNALS_DELETED", "deleted": deleted}


def _on_user_deleted(event_type, data):
    """FREQ-013: borra todo lo que tenemos del usuario."""
    user_id = data["user_id"]
    counts = {
        "recommendations": Recommendation.objects.filter(user_id=user_id).delete()[0],
        "batches": RecommendationBatch.objects.filter(user_id=user_id).delete()[0],
        "preferences": Preferences.objects.filter(user_id=user_id).delete()[0],
        "signals": UserSignal.objects.filter(user_id=user_id).delete()[0],
    }
    return {"result": "USER_DATA_DELETED", "deleted": counts}


# Tipo de evento → (serializer de data, handler)
HANDLERS = {
    "review.created": (_RatingData, _on_review_saved),
    "review.updated": (_RatingData, _on_review_saved),
    "review.deleted": (_UserBookData, _on_review_deleted),
    "library.book.added": (_LibraryAddedData, _on_library_changed),
    "library.book.status.changed": (_LibraryStatusData, _on_library_changed),
    "progress.completed": (_UserBookData, _on_progress_completed),
    "catalog.book.created": (_BookData, _on_catalog_book_changed),
    "catalog.book.updated": (_BookData, _on_catalog_book_changed),
    "catalog.book.deleted": (_BookData, _on_catalog_book_deleted),
    "user.deleted": (_UserData, _on_user_deleted),
}

EVENT_TYPES = list(HANDLERS)


def _camel(name):
    first, *rest = name.split("_")
    return first + "".join(part.capitalize() for part in rest)


def handle_event(event_type, data):
    """
    Valida ``data`` según el tipo y aplica el efecto. Lanza ``ValidationError`` (400) con los
    campos que fallan como ``data.<campo>``. ``event_type`` debe estar en ``HANDLERS``.
    """
    serializer_class, handler = HANDLERS[event_type]
    serializer = serializer_class(data=data)
    if not serializer.is_valid():
        raise serializers.ValidationError(
            {f"data.{_camel(field)}": errors for field, errors in serializer.errors.items()}
        )
    logger.info("received %s %s", event_type, dict(serializer.validated_data))
    return {"type": event_type, **handler(event_type, serializer.validated_data)}
