"""python manage.py seed: preferencias, señales y dos lotes terminados para u_123."""

from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from recommendations import services
from recommendations.models import Preferences, Recommendation, RecommendationBatch, UserSignal


def seed(*args):
    out = StringIO()
    call_command("seed", *args, stdout=out)
    return out.getvalue()


class SeedTests(TestCase):
    def test_creates_preferences(self):
        seed()
        prefs = Preferences.objects.get(user_id="u_123")
        self.assertTrue(prefs.personalization_enabled)
        self.assertEqual(prefs.liked_genres, ["Novela", "Realismo mágico"])
        self.assertEqual(prefs.excluded_genres, ["Policiaca"])
        self.assertEqual(prefs.languages, ["es", "en"])

    def test_creates_two_done_batches(self):
        seed()
        batches = list(RecommendationBatch.objects.filter(user_id="u_123").order_by("created_at"))

        self.assertEqual(len(batches), 2)
        self.assertEqual([b.origin for b in batches], ["USER", "SCHEDULED"])
        for batch in batches:
            with self.subTest(batch=batch.id):
                self.assertEqual(batch.status, "DONE")
                self.assertEqual(batch.size, 10)  # u_123 es MEDIUM en users.json
                self.assertEqual(batch.strategy, "PERSONALIZED")
                self.assertGreater(batch.finished_at, batch.created_at)
                self.assertEqual(batch.recommendations.count(), 10)

    def test_older_batch_has_responses(self):
        seed()
        older = RecommendationBatch.objects.get(user_id="u_123", origin="USER")
        statuses = sorted(older.recommendations.exclude(status="PENDING").values_list("status", flat=True))
        self.assertEqual(statuses, ["ACCEPTED", "DISMISSED"])
        self.assertFalse(older.recommendations.exclude(status="PENDING").filter(responded_at=None).exists())

        newer = RecommendationBatch.objects.get(user_id="u_123", origin="SCHEDULED")
        self.assertFalse(newer.recommendations.exclude(status="PENDING").exists())

    def test_creates_signals(self):
        seed()
        signals = UserSignal.objects.filter(user_id="u_123")
        self.assertEqual(signals.count(), 5)
        self.assertEqual(signals.get(book_id="bk_0001", kind="RATING").rating, 4)
        self.assertEqual(signals.get(book_id="bk_0002", kind="LIBRARY").library_status, "READING")
        self.assertTrue(signals.filter(book_id="bk_0001", kind="COMPLETED").exists())

    def test_does_not_publish_events(self):
        with self.assertNoLogs("events", level="INFO"):
            seed()

    def test_uses_at_most_one_batch_of_the_month(self):
        seed()
        self.assertLessEqual(services.batches_used_this_month("u_123"), 1)
        response = self.client.post(
            "/api/v1/recommendation-batches", HTTP_AUTHORIZATION="Bearer dummy-u_123", HTTP_X_PLAN="BASIC"
        )
        self.assertEqual(response.status_code, 202)

    def test_seeded_batches_visible_through_api(self):
        seed()
        body = self.client.get("/api/v1/recommendation-batches", HTTP_AUTHORIZATION="Bearer dummy-u_123").json()
        self.assertEqual(body["count"], 2)
        self.assertEqual([b["origin"] for b in body["results"]], ["SCHEDULED", "USER"])

    def test_idempotent(self):
        seed()
        seed()
        self.assertEqual(RecommendationBatch.objects.filter(user_id="u_123").count(), 2)
        self.assertEqual(Recommendation.objects.filter(user_id="u_123").count(), 20)
        self.assertEqual(Preferences.objects.filter(user_id="u_123").count(), 1)
        self.assertEqual(UserSignal.objects.filter(user_id="u_123").count(), 5)

    def test_keeps_other_users_without_reset(self):
        RecommendationBatch.objects.create(user_id="u_201", size=5)
        Preferences.objects.create(user_id="u_201")
        seed()
        self.assertTrue(RecommendationBatch.objects.filter(user_id="u_201").exists())
        self.assertTrue(Preferences.objects.filter(user_id="u_201").exists())

    def test_reset_removes_other_users(self):
        RecommendationBatch.objects.create(user_id="u_201", size=5)
        UserSignal.objects.create(user_id="u_201", book_id="bk_0001", kind="COMPLETED", source_event="progress.completed")
        output = seed("--reset")
        self.assertIn("todos los usuarios", output)
        self.assertFalse(RecommendationBatch.objects.filter(user_id="u_201").exists())
        self.assertFalse(UserSignal.objects.filter(user_id="u_201").exists())
        self.assertEqual(RecommendationBatch.objects.count(), 2)
