"""
``python manage.py seed``: datos de prueba para u_123 (lector_34, plan MEDIUM en users.json).

- Preferencias: le gustan Novela y Realismo mágico, excluye Policiaca, idiomas es y en.
- Dos lotes ya terminados (DONE), con las recomendaciones que da el motor dummy:
  - uno pedido por el usuario (USER) hace 14 días, con una recomendación aceptada y otra
    descartada para que las pestañas de estado tengan datos;
  - uno del recálculo automático (SCHEDULED) de ayer, todo pendiente.
  Como el SCHEDULED no consume, u_123 gasta como mucho 1 lote del mes: con ``X-Plan: BASIC``
  (2 al mes) todavía puede pedir otro.
- Señales del perfil de gustos: valoraciones, un libro en la biblioteca y una lectura
  completada, como si hubieran llegado por eventos.

Es idempotente: cada ejecución borra y vuelve a crear los datos de u_123. Con ``--reset``
borra además los datos de todos los usuarios. No publica eventos.
"""

from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone

from common.mock_data import get_user
from recommendations import engine, services
from recommendations.models import Preferences, Recommendation, RecommendationBatch, UserSignal

USER_ID = "u_123"

PREFERENCES = {
    "personalization_enabled": True,
    "liked_genres": ["Novela", "Realismo mágico"],
    "excluded_genres": ["Policiaca"],
    "languages": ["es", "en"],
}

# (bookId, tipo, valores, evento de origen, hace cuántos días)
SIGNALS = [
    ("bk_0001", UserSignal.Kind.RATING, {"rating": 4}, "review.created", 30),
    ("bk_0001", UserSignal.Kind.COMPLETED, {}, "progress.completed", 31),
    ("bk_0006", UserSignal.Kind.RATING, {"rating": 5}, "review.updated", 20),
    ("bk_0008", UserSignal.Kind.RATING, {"rating": 2}, "review.created", 12),
    ("bk_0002", UserSignal.Kind.LIBRARY, {"library_status": "READING"}, "library.book.status.changed", 5),
]

MODELS = [Recommendation, RecommendationBatch, Preferences, UserSignal]


class Command(BaseCommand):
    help = "Crea datos de prueba: preferencias, señales y dos lotes terminados para u_123."

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset", action="store_true", help="Borra antes los datos de todos los usuarios, no solo de u_123."
        )

    def handle(self, *args, **options):
        deleted = self._clear(everyone=options["reset"])
        now = timezone.now()

        Preferences.objects.create(user_id=USER_ID, **PREFERENCES)

        for book_id, kind, values, event, days_ago in SIGNALS:
            UserSignal.objects.create(
                user_id=USER_ID,
                book_id=book_id,
                kind=kind,
                source_event=event,
                updated_at=now - timedelta(days=days_ago),
                **values,
            )

        older = self._done_batch(RecommendationBatch.Origin.USER, now - timedelta(days=14))
        newer = self._done_batch(RecommendationBatch.Origin.SCHEDULED, now - timedelta(days=1))
        self._respond(older, now - timedelta(days=13))

        scope = "todos los usuarios" if options["reset"] else USER_ID
        self.stdout.write(f"Borrados los datos anteriores de {scope}: {deleted} filas.")
        self.stdout.write(
            self.style.SUCCESS(
                f"Creados para {USER_ID}: preferencias, {len(SIGNALS)} señales y 2 lotes DONE "
                f"({older.id} USER con {older.recommendations.count()} recomendaciones, "
                f"{newer.id} SCHEDULED con {newer.recommendations.count()})."
            )
        )

    def _clear(self, everyone):
        total = 0
        for model in MODELS:
            queryset = model.objects.all() if everyone else model.objects.filter(user_id=USER_ID)
            total += queryset.delete()[0]
        return total

    def _done_batch(self, origin, created_at):
        plan = (get_user(USER_ID) or {}).get("plan", settings.DEFAULT_PLAN)
        finished_at = created_at + timedelta(seconds=settings.BATCH_DELAY_SECONDS)
        batch = RecommendationBatch.objects.create(
            user_id=USER_ID,
            size=settings.PLAN_LIMITS[plan][services.BATCH_SIZE],
            origin=origin,
            strategy=engine.choose_strategy(USER_ID),
            status=RecommendationBatch.Status.DONE,
            created_at=created_at,
            finished_at=finished_at,
        )
        services.create_recommendations(batch, finished_at)
        return batch

    def _respond(self, batch, responded_at):
        """Acepta la mejor recomendación del lote y descarta la segunda."""
        best, second = list(batch.recommendations.order_by("-score", "book_id")[:2])
        for rec, status in [(best, Recommendation.Status.ACCEPTED), (second, Recommendation.Status.DISMISSED)]:
            rec.status = status
            rec.responded_at = responded_at
            rec.save(update_fields=["status", "responded_at"])
