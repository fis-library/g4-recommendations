"""
Modelos del micro de Recomendaciones (colecciones de MongoDB).

- IREQ-001 ``RecommendationBatch``: userId, status (PENDING / DONE / FAILED), size,
  origin (USER / SCHEDULED), strategy (PERSONALIZED / TRENDING), createdAt, finishedAt.
- IREQ-002 ``Recommendation``: batch, userId, bookId, score (0-1), motivo (texto, libro o
  género que lo origina), status (PENDING / ACCEPTED / DISMISSED / NOT_INTERESTED),
  createdAt, respondedAt.

Pendientes (otros issues):

- IREQ-003 ``Preferences``: userId (único), personalizationEnabled, likedGenres,
  excludedGenres, languages (listas), updatedAt.
- IREQ-004 ``UserSignal``: perfil de gustos alimentado por eventos (valoraciones, biblioteca,
  lecturas completadas).
- IREQ-005 ``IndexedBook``: copia de Catálogo (de momento sale de ``common/data/books.json``).
"""

import uuid

from django.db import models
from django.utils import timezone


def _new_id(prefix):
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


def new_batch_id():
    return _new_id("b")


def new_recommendation_id():
    return _new_id("r")


class RecommendationBatch(models.Model):
    """IREQ-001: lote de recomendaciones. Id legible tipo ``b_1a2b3c4d5e``."""

    class Status(models.TextChoices):
        PENDING = "PENDING", "En curso"
        DONE = "DONE", "Listo"
        FAILED = "FAILED", "Fallido"

    class Origin(models.TextChoices):
        USER = "USER", "Pedido por el usuario"
        SCHEDULED = "SCHEDULED", "Recálculo automático"

    class Strategy(models.TextChoices):
        PERSONALIZED = "PERSONALIZED", "Personalizada"
        TRENDING = "TRENDING", "Tendencias"

    id = models.CharField(primary_key=True, max_length=32, default=new_batch_id, editable=False)
    user_id = models.CharField(max_length=64, db_index=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    size = models.PositiveIntegerField(help_text="Tamaño pedido (según el plan, PREQ-002).")
    origin = models.CharField(max_length=16, choices=Origin.choices, default=Origin.USER)
    strategy = models.CharField(max_length=16, choices=Strategy.choices, default=Strategy.PERSONALIZED)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "lote de recomendaciones"
        verbose_name_plural = "lotes de recomendaciones"

    def __str__(self):
        return f"{self.id} ({self.user_id}, {self.status})"


class Recommendation(models.Model):
    """IREQ-002: un libro recomendado dentro de un lote. Id legible tipo ``r_1a2b3c4d5e``."""

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pendiente"
        ACCEPTED = "ACCEPTED", "Añadida a la wishlist"
        DISMISSED = "DISMISSED", "Descartada"
        NOT_INTERESTED = "NOT_INTERESTED", "No me interesa"

    id = models.CharField(primary_key=True, max_length=32, default=new_recommendation_id, editable=False)
    batch = models.ForeignKey(RecommendationBatch, on_delete=models.CASCADE, related_name="recommendations")
    user_id = models.CharField(max_length=64, db_index=True)
    book_id = models.CharField(max_length=32)
    score = models.FloatField(help_text="Afinidad de 0 a 1.")
    reason_text = models.CharField(max_length=300, blank=True, default="")
    reason_book_id = models.CharField(max_length=32, blank=True, default="")
    reason_genre = models.CharField(max_length=64, blank=True, default="")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(default=timezone.now)
    responded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-score"]
        verbose_name = "recomendación"
        verbose_name_plural = "recomendaciones"

    def __str__(self):
        return f"{self.id} ({self.book_id}, {self.score:.2f})"
