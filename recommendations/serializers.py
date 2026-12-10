"""
Serializers del micro de Recomendaciones.

Hecho:

- ``BatchCreatedSerializer``: respuesta 202 de POST /recommendation-batches.
- ``BatchSerializer`` (lista, sin ``recommendations``) y ``BatchDetailSerializer`` (con ellas).
- ``RecommendationUsageSerializer``: GET /recommendation-usage/me.
- ``RecalculateResultSerializer``: POST /dev/recalculate.

Pendiente (otros issues):

- ``RecommendationSerializer`` (book, score, averageRating, status, reason / reasonLocked) y
  ``RecommendationResponseSerializer`` (PATCH con ACCEPTED, DISMISSED o NOT_INTERESTED).
- ``PreferencesSerializer`` (valida géneros existentes y que no estén en las dos listas).
- ``SimilarBookSerializer``, ``TrendingBookSerializer``.
"""

from rest_framework import serializers

from recommendations.models import Recommendation, RecommendationBatch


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
