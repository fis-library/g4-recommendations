"""
Serializers del micro de Recomendaciones.

Hecho:

- ``BatchCreatedSerializer``: respuesta 202 de POST /recommendation-batches.

Pendiente (otros issues):

- ``RecommendationBatchSerializer`` (con y sin ``recommendations``).
- ``RecommendationSerializer`` (book, score, averageRating, status, reason / reasonLocked) y
  ``RecommendationResponseSerializer`` (PATCH con ACCEPTED, DISMISSED o NOT_INTERESTED).
- ``PreferencesSerializer`` (valida géneros existentes y que no estén en las dos listas).
- ``SimilarBookSerializer``, ``TrendingBookSerializer``, ``RecommendationUsageSerializer``.
"""

from rest_framework import serializers

from recommendations.models import RecommendationBatch


class BatchCreatedSerializer(serializers.ModelSerializer):
    """``{ "id": "b_77", "status": "PENDING", "size": 10, "createdAt": "..." }``"""

    class Meta:
        model = RecommendationBatch
        fields = ["id", "status", "size", "created_at"]
