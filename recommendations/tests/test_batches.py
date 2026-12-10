"""Lotes de recomendaciones: pedir lote y cálculo en segundo plano simulado (FREQ-001)."""

from datetime import timedelta

from django.test import TestCase, override_settings
from django.utils import timezone

from recommendations import services
from recommendations.models import Recommendation, RecommendationBatch

URL = "/api/v1/recommendation-batches"


def auth(user_id="u_123", plan=None):
    headers = {"HTTP_AUTHORIZATION": f"Bearer dummy-{user_id}"}
    if plan:
        headers["HTTP_X_PLAN"] = plan
    return headers


def make_due(batch):
    """Simula que ya ha pasado BATCH_DELAY_SECONDS desde que se pidió el lote."""
    past = timezone.now() - timedelta(minutes=1)
    RecommendationBatch.objects.filter(pk=batch.pk).update(created_at=past)
    batch.refresh_from_db()
    return batch


class RequestBatchTests(TestCase):
    def post(self, **headers):
        return self.client.post(URL, **headers)

    def test_requires_token(self):
        response = self.post()
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["code"], "UNAUTHENTICATED")

    def test_creates_pending_batch(self):
        response = self.post(**auth(plan="MEDIUM"))

        self.assertEqual(response.status_code, 202, response.content)
        body = response.json()
        self.assertEqual(set(body), {"id", "status", "size", "createdAt"})
        self.assertTrue(body["id"].startswith("b_"))
        self.assertEqual(body["status"], "PENDING")
        self.assertEqual(body["size"], 10)
        self.assertRegex(body["createdAt"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
        self.assertEqual(response["Location"], f"/api/v1/recommendation-batches/{body['id']}")

        batch = RecommendationBatch.objects.get(pk=body["id"])
        self.assertEqual(batch.user_id, "u_123")
        self.assertEqual(batch.origin, RecommendationBatch.Origin.USER)
        self.assertFalse(batch.recommendations.exists())

    def test_size_depends_on_plan(self):
        for user_id, plan, size in [("u_201", "BASIC", 5), ("u_202", "MEDIUM", 10), ("u_203", "ADVANCED", 20)]:
            with self.subTest(plan=plan):
                self.assertEqual(self.post(**auth(user_id, plan)).json()["size"], size)

    def test_default_plan_is_basic(self):
        self.assertEqual(self.post(**auth()).json()["size"], 5)

    def test_strategy_personalized_for_known_user_trending_for_new_user(self):
        known = self.post(**auth("u_123")).json()["id"]
        new = self.post(**auth("u_999")).json()["id"]
        self.assertEqual(RecommendationBatch.objects.get(pk=known).strategy, "PERSONALIZED")
        self.assertEqual(RecommendationBatch.objects.get(pk=new).strategy, "TRENDING")

    def test_conflict_when_batch_in_progress(self):
        first = self.post(**auth()).json()["id"]

        response = self.post(**auth())

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["code"], "BATCH_IN_PROGRESS")
        self.assertEqual(response.json()["batchId"], first)
        self.assertEqual(RecommendationBatch.objects.count(), 1)

    def test_in_progress_is_per_user(self):
        self.post(**auth("u_123"))
        self.assertEqual(self.post(**auth("u_201")).status_code, 202)

    def test_can_request_again_once_previous_batch_is_done(self):
        first = RecommendationBatch.objects.get(pk=self.post(**auth()).json()["id"])
        make_due(first)

        response = self.post(**auth())

        self.assertEqual(response.status_code, 202)
        first.refresh_from_db()
        self.assertEqual(first.status, "DONE")

    def test_monthly_limit(self):
        # BASIC: 2 lotes al mes
        for _ in range(2):
            RecommendationBatch.objects.create(user_id="u_123", size=5, status="DONE")

        response = self.post(**auth(plan="BASIC"))

        self.assertEqual(response.status_code, 403)
        body = response.json()
        self.assertEqual(body["code"], "USAGE_LIMIT_EXCEEDED")
        self.assertEqual(body["limit"], "maxRecommendationBatches")
        self.assertEqual(body["value"], 2)
        self.assertRegex(body["renewsAt"], r"^\d{4}-\d{2}-01$")
        self.assertIn("message", body)

    def test_higher_plan_has_more_batches(self):
        for _ in range(2):
            RecommendationBatch.objects.create(user_id="u_123", size=5, status="DONE")
        self.assertEqual(self.post(**auth(plan="MEDIUM")).status_code, 202)

    def test_limit_ignores_previous_months_scheduled_and_other_users(self):
        last_month = services.month_start() - timedelta(days=1)
        RecommendationBatch.objects.create(user_id="u_123", size=5, status="DONE", created_at=last_month)
        RecommendationBatch.objects.create(user_id="u_123", size=5, status="DONE", origin="SCHEDULED")
        RecommendationBatch.objects.create(user_id="u_201", size=5, status="DONE")
        RecommendationBatch.objects.create(user_id="u_123", size=5, status="DONE")

        self.assertEqual(services.batches_used_this_month("u_123"), 1)
        self.assertEqual(self.post(**auth(plan="BASIC")).status_code, 202)

    def test_unknown_plan(self):
        response = self.post(**auth(plan="GOLD"))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "VALIDATION_ERROR")


class CompleteBatchTests(TestCase):
    def create(self, user_id="u_123", size=10, strategy="PERSONALIZED"):
        return RecommendationBatch.objects.create(user_id=user_id, size=size, strategy=strategy)

    def test_not_completed_before_delay(self):
        batch = self.create()
        self.assertEqual(services.complete_due_batches(), 0)
        batch.refresh_from_db()
        self.assertEqual(batch.status, "PENDING")

    def test_completed_after_delay(self):
        batch = make_due(self.create(size=4))

        with self.assertLogs("events", level="INFO") as logs:
            self.assertEqual(services.complete_due_batches(), 1)

        batch.refresh_from_db()
        self.assertEqual(batch.status, "DONE")
        self.assertEqual(batch.finished_at, batch.created_at + timedelta(seconds=5))

        recs = list(batch.recommendations.all())
        self.assertEqual(len(recs), 4)
        self.assertEqual(len({r.book_id for r in recs}), 4)
        for rec in recs:
            self.assertEqual(rec.user_id, "u_123")
            self.assertEqual(rec.status, "PENDING")
            self.assertTrue(0 <= rec.score <= 1)
        scores = [r.score for r in recs]
        self.assertEqual(scores, sorted(scores, reverse=True))

        self.assertEqual(len(logs.output), 1)
        self.assertIn('"type": "recommendation.batch.ready"', logs.output[0])
        self.assertIn(batch.id, logs.output[0])

    def test_completes_only_once(self):
        batch = make_due(self.create())
        self.assertTrue(services.complete_batch(batch))
        self.assertFalse(services.complete_batch(batch))
        self.assertEqual(Recommendation.objects.filter(batch=batch).count(), batch.size)

    def test_size_capped_by_catalog(self):
        # El catálogo mock tiene 10 libros; ADVANCED pide 20.
        batch = make_due(self.create(size=20))
        services.complete_batch(batch)
        self.assertEqual(batch.recommendations.count(), 10)

    def test_trending_batch(self):
        batch = make_due(self.create(user_id="u_999", size=3, strategy="TRENDING"))
        services.complete_batch(batch)
        self.assertEqual(
            list(batch.recommendations.values_list("book_id", flat=True)),
            ["bk_0007", "bk_0003", "bk_0005"],
        )

    def test_filter_by_user(self):
        mine = make_due(self.create("u_123"))
        other = make_due(self.create("u_201"))
        self.assertEqual(services.complete_due_batches("u_123"), 1)
        mine.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual((mine.status, other.status), ("DONE", "PENDING"))

    @override_settings(BATCH_DELAY_SECONDS=0)
    def test_delay_from_settings(self):
        batch = self.create()
        self.assertEqual(services.complete_due_batches(), 1)
        batch.refresh_from_db()
        self.assertEqual(batch.finished_at, batch.created_at)
