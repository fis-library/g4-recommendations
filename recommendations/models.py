"""
Modelos del micro de Recomendaciones (colecciones de MongoDB).

- IREQ-001 ``RecommendationBatch``: userId, status (PENDING / DONE / FAILED), size,
  origin (USER / SCHEDULED), strategy (PERSONALIZED / TRENDING), createdAt, finishedAt.
- IREQ-002 ``Recommendation``: batch, userId, bookId, score (0-1), motivo (texto, libro o
  género que lo origina), status (PENDING / ACCEPTED / DISMISSED / NOT_INTERESTED),
  createdAt, respondedAt.
- IREQ-003 ``Preferences``: userId (único), personalizationEnabled, likedGenres,
  excludedGenres, languages (listas), updatedAt.
- IREQ-004 ``UserSignal``: perfil de gustos (tabla de señales) alimentado por eventos
  (valoraciones, biblioteca, lecturas completadas). Una fila por (usuario, libro, tipo).

Pendiente (otros issues):

- IREQ-005 ``IndexedBook``: copia de Catálogo (de momento sale de ``common/data/books.json``).
"""

import uuid

from django.db import models
from django.utils import timezone
from django_mongodb_backend.fields import ArrayField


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


class Preferences(models.Model):
    """
    IREQ-003: preferencias de recomendación de un usuario (FREQ-007). Una por usuario.

    Si el usuario nunca las ha guardado no hay fila: se usan los valores por defecto
    (personalización activa y listas vacías).
    """

    user_id = models.CharField(max_length=64, unique=True)
    personalization_enabled = models.BooleanField(default=True)
    liked_genres = ArrayField(models.CharField(max_length=64), default=list, blank=True)
    excluded_genres = ArrayField(models.CharField(max_length=64), default=list, blank=True)
    languages = ArrayField(models.CharField(max_length=8), default=list, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "preferencias"
        verbose_name_plural = "preferencias"

    def __str__(self):
        return f"Preferencias de {self.user_id}"


class UserSignal(models.Model):
    """
    IREQ-004: señal del perfil de gustos (vista materializada alimentada por eventos, FREQ-011).

    Una fila por (usuario, libro, tipo); un evento nuevo del mismo tipo la sobrescribe:

    - RATING: nota que el usuario dio al libro (``review.created`` / ``review.updated``;
      ``review.deleted`` la borra). Copia de Reseñas.
    - LIBRARY: el libro está en su biblioteca, con su estado (``library.book.added`` /
      ``library.book.status.changed``). Copia de Biblioteca.
    - COMPLETED: lectura completada (``progress.completed``). Copia de Estadísticas.
    """

    class Kind(models.TextChoices):
        RATING = "RATING", "Valoración"
        LIBRARY = "LIBRARY", "En la biblioteca"
        COMPLETED = "COMPLETED", "Lectura completada"

    user_id = models.CharField(max_length=64, db_index=True)
    book_id = models.CharField(max_length=32)
    kind = models.CharField(max_length=16, choices=Kind.choices)
    rating = models.PositiveSmallIntegerField(null=True, blank=True, help_text="Solo en RATING (1-5).")
    library_status = models.CharField(max_length=32, blank=True, default="", help_text="Solo en LIBRARY.")
    source_event = models.CharField(max_length=64, help_text="Último evento que la actualizó.")
    updated_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-updated_at"]
        verbose_name = "señal del perfil de gustos"
        verbose_name_plural = "señales del perfil de gustos"
        constraints = [
            models.UniqueConstraint(fields=["user_id", "book_id", "kind"], name="unique_signal_per_user_book_kind"),
        ]

    def __str__(self):
        return f"{self.user_id} {self.kind} {self.book_id}"
