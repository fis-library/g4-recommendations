"""
Serializers del micro de Recomendaciones.

Hecho:

- ``BatchCreatedSerializer``: respuesta 202 de POST /recommendation-batches.
- ``BatchSerializer`` (lista, sin ``recommendations``) y ``BatchDetailSerializer`` (con ellas).
- ``RecommendationUsageSerializer``: GET /recommendation-usage/me.
- ``RecalculateResultSerializer``: POST /dev/recalculate.
- ``DevEventSerializer`` / ``DevEventResultSerializer``: POST /dev/events.
- Preferencias (FREQ-007), mis recomendaciones (FREQ-003 a FREQ-006), libros parecidos
  (FREQ-008) y tendencias (FREQ-009).
"""

from django.conf import settings
from rest_framework import serializers

from recommendations import engine
from recommendations.event_handlers import EVENT_TYPES
from recommendations.models import Recommendation, RecommendationBatch
from recommendations.services import RESPONSE_STATUSES

MAX_PREFERENCE_ITEMS = 20


class BatchCreatedSerializer(serializers.ModelSerializer):
    """``{ "id": "b_77", "status": "PENDING", "size": 10, "createdAt": "..." }``"""

    class Meta:
        model = RecommendationBatch
        fields = ["id", "status", "size", "created_at"]


class BatchSerializer(serializers.ModelSerializer):
    """Lote sin sus recomendaciones (GET /recommendation-batches)."""

    class Meta:
        model = RecommendationBatch
        fields = ["id", "status", "size", "strategy", "origin", "created_at", "finished_at"]


class BatchRecommendationSerializer(serializers.ModelSerializer):
    """Recomendación resumida dentro del detalle de un lote."""

    class Meta:
        model = Recommendation
        fields = ["id", "book_id", "score", "status"]


class BatchDetailSerializer(BatchSerializer):
    """Lote con sus recomendaciones (vacías mientras está PENDING)."""

    recommendations = BatchRecommendationSerializer(many=True, read_only=True)

    class Meta(BatchSerializer.Meta):
        fields = BatchSerializer.Meta.fields + ["recommendations"]


class PaginatedBatchListSerializer(serializers.Serializer):
    """Solo para OpenAPI: ``{count, next, previous, results}``."""

    count = serializers.IntegerField()
    next = serializers.CharField(allow_null=True)
    previous = serializers.CharField(allow_null=True)
    results = BatchSerializer(many=True)


class DevEventSerializer(serializers.Serializer):
    """Entrada de POST /dev/events: ``{ "type": "progress.completed", "data": {...} }``."""

    type = serializers.ChoiceField(choices=EVENT_TYPES)
    data = serializers.DictField()


class DevEventResultSerializer(serializers.Serializer):
    """Respuesta 202 de POST /dev/events. ``kind`` y ``deleted`` según el tipo de evento."""

    type = serializers.CharField()
    result = serializers.ChoiceField(
        choices=["SIGNAL_SAVED", "SIGNAL_DELETED", "SIGNALS_DELETED", "USER_DATA_DELETED", "LOGGED_ONLY"]
    )
    kind = serializers.CharField(required=False)
    deleted = serializers.JSONField(required=False, help_text="Número de filas, o por colección en user.deleted.")


class RecalculateCreatedSerializer(serializers.Serializer):
    batch_id = serializers.CharField()
    user_id = serializers.CharField()
    plan = serializers.CharField()
    size = serializers.IntegerField()


class RecalculateSkippedSerializer(serializers.Serializer):
    user_id = serializers.CharField()
    reason = serializers.CharField()
    batch_id = serializers.CharField()


class RecalculateResultSerializer(serializers.Serializer):
    """Respuesta 202 de POST /dev/recalculate: lotes creados y usuarios saltados."""

    created = RecalculateCreatedSerializer(many=True)
    skipped = RecalculateSkippedSerializer(many=True)


class RecommendationUsageSerializer(serializers.Serializer):
    """``{ "plan", "limit", "used", "max", "batchSize", "renewsAt" }``"""

    plan = serializers.CharField()
    limit = serializers.CharField()
    used = serializers.IntegerField()
    max = serializers.IntegerField()
    batch_size = serializers.IntegerField()
    renews_at = serializers.DateField()


# --- Preferencias (FREQ-007) ---


class PreferencesSerializer(serializers.Serializer):
    personalization_enabled = serializers.BooleanField()
    liked_genres = serializers.ListField(
        child=serializers.CharField(), required=False, default=list, max_length=MAX_PREFERENCE_ITEMS
    )
    excluded_genres = serializers.ListField(
        child=serializers.CharField(), required=False, default=list, max_length=MAX_PREFERENCE_ITEMS
    )
    languages = serializers.ListField(
        child=serializers.RegexField(r"^[a-z]{2}$", error_messages={"invalid": "Código ISO 639-1 (p. ej. es)."}),
        required=False,
        default=list,
        max_length=MAX_PREFERENCE_ITEMS,
    )
    updated_at = serializers.DateTimeField(read_only=True, allow_null=True)

    def _canonical_genres(self, values):
        """Valida que los géneros existan en el catálogo y los devuelve con su nombre exacto, sin repetidos."""
        known = {genre.casefold(): genre for genre in engine.catalog_genres()}
        unknown = [value for value in values if value.casefold() not in known]
        if unknown:
            raise serializers.ValidationError(f"Géneros que no existen: {', '.join(unknown)}.")
        return list(dict.fromkeys(known[value.casefold()] for value in values))

    def validate_liked_genres(self, value):
        return self._canonical_genres(value)

    def validate_excluded_genres(self, value):
        return self._canonical_genres(value)

    def validate_languages(self, value):
        return list(dict.fromkeys(value))

    def validate(self, attrs):
        both = set(attrs.get("liked_genres", [])) & set(attrs.get("excluded_genres", []))
        if both:
            raise serializers.ValidationError(
                {"excluded_genres": [f"No puede estar en las dos listas: {', '.join(sorted(both))}."]}
            )
        return attrs


# --- Mis recomendaciones (FREQ-003 a FREQ-006) ---


class RecommendationQuerySerializer(serializers.Serializer):
    """Parámetros de GET /recommendations (en camelCase porque la query no se convierte)."""

    status = serializers.ChoiceField(choices=Recommendation.Status.choices, required=False)
    batchId = serializers.CharField(required=False)  # noqa: N815
    genre = serializers.CharField(required=False)
    language = serializers.RegexField(r"^[a-z]{2}$", required=False)


class BookCardSerializer(serializers.Serializer):
    title = serializers.CharField()
    authors = serializers.ListField(child=serializers.CharField())
    genres = serializers.ListField(child=serializers.CharField())
    language = serializers.CharField(allow_null=True)
    cover_url = serializers.CharField(allow_null=True)


class ReasonSerializer(serializers.Serializer):
    text = serializers.CharField()
    based_on_book_id = serializers.CharField(allow_null=True)
    based_on_genre = serializers.CharField(allow_null=True)


class RecommendationSerializer(serializers.Serializer):
    id = serializers.CharField()
    batch_id = serializers.CharField()
    book_id = serializers.CharField()
    book = BookCardSerializer(allow_null=True)
    score = serializers.FloatField(help_text="Afinidad de 0 a 1")
    average_rating = serializers.FloatField(allow_null=True)
    status = serializers.ChoiceField(choices=Recommendation.Status.choices)
    reason = ReasonSerializer(allow_null=True, help_text="Solo en ADVANCED (PREQ-003)")
    reason_locked = serializers.BooleanField(help_text="true si el plan no incluye el motivo («en ADVANCED»)")
    created_at = serializers.DateTimeField()
    responded_at = serializers.DateTimeField(allow_null=True)


class RecommendationResponseSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=RESPONSE_STATUSES)


# --- Libros parecidos (FREQ-008) ---


class SimilarBooksQuerySerializer(serializers.Serializer):
    limit = serializers.IntegerField(min_value=1, max_value=20, default=settings.SIMILAR_BOOKS_DEFAULT_LIMIT)


class SimilarBookSerializer(serializers.Serializer):
    book_id = serializers.CharField()
    title = serializers.CharField()
    authors = serializers.ListField(child=serializers.CharField())
    affinity = serializers.FloatField()


class SimilarBooksSerializer(serializers.Serializer):
    book_id = serializers.CharField()
    results = SimilarBookSerializer(many=True)


# --- Tendencias (FREQ-009) ---


class TrendingQuerySerializer(serializers.Serializer):
    period = serializers.ChoiceField(choices=engine.PERIODS, default="week")
    genre = serializers.CharField(required=False)
    limit = serializers.IntegerField(min_value=1, max_value=50, default=settings.TRENDING_DEFAULT_LIMIT)


class TrendingBookSerializer(serializers.Serializer):
    rank = serializers.IntegerField()
    book_id = serializers.CharField()
    title = serializers.CharField()
    authors = serializers.ListField(child=serializers.CharField())
    genres = serializers.ListField(child=serializers.CharField())
    average_rating = serializers.FloatField(allow_null=True)
    review_count = serializers.IntegerField()
    added_this_week = serializers.IntegerField()
    added_this_month = serializers.IntegerField()


class TrendingSerializer(serializers.Serializer):
    period = serializers.CharField()
    results = TrendingBookSerializer(many=True)
