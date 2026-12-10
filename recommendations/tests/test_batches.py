"""Lotes de recomendaciones: pedir lote, cálculo simulado, consulta y recálculo (FREQ-001, 002, 010)."""

from datetime import timedelta

from django.test import TestCase, override_settings
from django.utils import timezone

from common.plans import next_renewal_date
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


class ListBatchesTests(TestCase):
    def test_requires_token(self):
        response = self.client.get(URL)
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["code"], "UNAUTHENTICATED")

    def test_empty(self):
        response = self.client.get(URL, **auth())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"count": 0, "next": None, "previous": None, "results": []})

    def test_only_mine_most_recent_first_without_recommendations(self):
        now = timezone.now()
        old = RecommendationBatch.objects.create(
            user_id="u_123", size=5, status="DONE", created_at=now - timedelta(days=2),
            finished_at=now - timedelta(days=2),
        )
        new = RecommendationBatch.objects.create(user_id="u_123", size=5, created_at=now)
        RecommendationBatch.objects.create(user_id="u_201", size=5, created_at=now)

        body = self.client.get(URL, **auth()).json()

        self.assertEqual(body["count"], 2)
        self.assertEqual([b["id"] for b in body["results"]], [new.id, old.id])
        self.assertEqual(
            set(body["results"][0]),
            {"id", "status", "size", "strategy", "origin", "createdAt", "finishedAt"},
        )
        self.assertIsNone(body["results"][0]["finishedAt"])

    def test_pagination(self):
        for i in range(3):
            RecommendationBatch.objects.create(
                user_id="u_123", size=5, status="DONE", created_at=timezone.now() - timedelta(hours=i)
            )
        body = self.client.get(URL + "?limit=2&offset=0", **auth()).json()
        self.assertEqual(body["count"], 3)
        self.assertEqual(len(body["results"]), 2)
        self.assertIn("offset=2", body["next"])
        self.assertIsNone(body["previous"])

    def test_completes_due_batches(self):
        batch = make_due(RecommendationBatch.objects.create(user_id="u_123", size=5))
        body = self.client.get(URL, **auth()).json()
        self.assertEqual(body["results"][0]["id"], batch.id)
        self.assertEqual(body["results"][0]["status"], "DONE")
        self.assertIsNotNone(body["results"][0]["finishedAt"])


class BatchDetailTests(TestCase):
    def url(self, batch_id):
        return f"{URL}/{batch_id}"

    def test_requires_token(self):
        self.assertEqual(self.client.get(self.url("b_77")).status_code, 401)

    def test_pending_batch_has_no_recommendations(self):
        batch_id = self.client.post(URL, **auth(plan="MEDIUM")).json()["id"]

        response = self.client.get(self.url(batch_id), **auth())

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["id"], batch_id)
        self.assertEqual(body["status"], "PENDING")
        self.assertEqual(body["size"], 10)
        self.assertEqual(body["strategy"], "PERSONALIZED")
        self.assertEqual(body["origin"], "USER")
        self.assertIsNone(body["finishedAt"])
        self.assertEqual(body["recommendations"], [])

    def test_done_after_delay_with_recommendations(self):
        batch_id = self.client.post(URL, **auth(plan="BASIC")).json()["id"]
        make_due(RecommendationBatch.objects.get(pk=batch_id))

        with self.assertLogs("events", level="INFO") as logs:
            body = self.client.get(self.url(batch_id), **auth()).json()

        self.assertEqual(body["status"], "DONE")
        self.assertRegex(body["finishedAt"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
        self.assertEqual(len(body["recommendations"]), 5)
        first = body["recommendations"][0]
        self.assertEqual(set(first), {"id", "bookId", "score", "status"})
        self.assertTrue(first["id"].startswith("r_"))
        self.assertTrue(first["bookId"].startswith("bk_"))
        self.assertEqual(first["status"], "PENDING")
        scores = [r["score"] for r in body["recommendations"]]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertIn("recommendation.batch.ready", logs.output[0])

        # Un segundo GET no vuelve a publicar ni a crear recomendaciones.
        second = self.client.get(self.url(batch_id), **auth()).json()
        self.assertEqual(second["recommendations"], body["recommendations"])

    def test_not_found(self):
        response = self.client.get(self.url("b_nope"), **auth())
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["code"], "BATCH_NOT_FOUND")

    def test_other_users_batch_is_not_found(self):
        batch = RecommendationBatch.objects.create(user_id="u_201", size=5)
        response = self.client.get(self.url(batch.id), **auth("u_123"))
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["code"], "BATCH_NOT_FOUND")


class UsageTests(TestCase):
    URL = "/api/v1/recommendation-usage/me"

    def test_requires_token(self):
        self.assertEqual(self.client.get(self.URL).status_code, 401)

    def test_no_usage(self):
        body = self.client.get(self.URL, **auth(plan="MEDIUM")).json()
        self.assertEqual(
            body,
            {
                "plan": "MEDIUM",
                "limit": "maxRecommendationBatches",
                "used": 0,
                "max": 8,
                "batchSize": 10,
                "renewsAt": next_renewal_date().isoformat(),
            },
        )

    def test_default_plan_is_basic(self):
        body = self.client.get(self.URL, **auth()).json()
        self.assertEqual((body["plan"], body["max"], body["batchSize"]), ("BASIC", 2, 5))

    def test_counts_only_my_user_batches_this_month(self):
        last_month = services.month_start() - timedelta(days=1)
        RecommendationBatch.objects.create(user_id="u_123", size=5, status="DONE")
        RecommendationBatch.objects.create(user_id="u_123", size=5)
        RecommendationBatch.objects.create(user_id="u_123", size=5, status="DONE", origin="SCHEDULED")
        RecommendationBatch.objects.create(user_id="u_123", size=5, status="DONE", created_at=last_month)
        RecommendationBatch.objects.create(user_id="u_201", size=5, status="DONE")

        body = self.client.get(self.URL, **auth(plan="ADVANCED")).json()

        self.assertEqual((body["used"], body["max"], body["batchSize"]), (2, 30, 20))

    def test_post_increments_usage(self):
        self.client.post(URL, **auth())
        self.assertEqual(self.client.get(self.URL, **auth()).json()["used"], 1)

    def test_unknown_plan(self):
        response = self.client.get(self.URL, **auth(plan="GOLD"))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "VALIDATION_ERROR")


class RecalculateTests(TestCase):
    """POST /dev/recalculate (FREQ-010). Planes de users.json: u_123 y u_203 MEDIUM, u_201 ADVANCED, u_202 BASIC."""

    URL = "/api/v1/dev/recalculate"

    def post(self):
        return self.client.post(self.URL)

    def test_no_token_needed(self):
        self.assertEqual(self.post().status_code, 202)

    def test_creates_scheduled_batches_for_medium_and_advanced(self):
        response = self.post()

        self.assertEqual(response.status_code, 202)
        body = response.json()
        self.assertEqual(body["skipped"], [])
        created = {c["userId"]: c for c in body["created"]}
        self.assertEqual(set(created), {"u_123", "u_201", "u_203"})
        self.assertEqual((created["u_123"]["plan"], created["u_123"]["size"]), ("MEDIUM", 10))
        self.assertEqual((created["u_201"]["plan"], created["u_201"]["size"]), ("ADVANCED", 20))

        batches = RecommendationBatch.objects.all()
        self.assertEqual(batches.count(), 3)
        for batch in batches:
            self.assertEqual(batch.origin, "SCHEDULED")
            self.assertEqual(batch.status, "PENDING")
        self.assertEqual(
            set(batches.values_list("id", flat=True)), {c["batchId"] for c in body["created"]}
        )

    def test_basic_users_are_not_recalculated(self):
        self.post()
        self.assertFalse(RecommendationBatch.objects.filter(user_id="u_202").exists())

    def test_skips_users_with_batch_in_progress(self):
        in_progress = RecommendationBatch.objects.create(user_id="u_123", size=10)

        body = self.post().json()

        self.assertEqual(
            body["skipped"], [{"userId": "u_123", "reason": "BATCH_IN_PROGRESS", "batchId": in_progress.id}]
        )
        self.assertNotIn("u_123", {c["userId"] for c in body["created"]})
        self.assertEqual(RecommendationBatch.objects.filter(user_id="u_123").count(), 1)

    def test_completes_due_batches_before_checking(self):
        make_due(RecommendationBatch.objects.create(user_id="u_123", size=10))
        body = self.post().json()
        self.assertIn("u_123", {c["userId"] for c in body["created"]})

    def test_does_not_consume_monthly_limit(self):
        self.post()
        RecommendationBatch.objects.filter(origin="SCHEDULED").update(status="DONE")

        self.assertEqual(services.batches_used_this_month("u_123"), 0)
        usage = self.client.get("/api/v1/recommendation-usage/me", **auth("u_123", "MEDIUM")).json()
        self.assertEqual(usage["used"], 0)

    def test_scheduled_batch_completes_and_is_visible_to_user(self):
        batch_id = {c["userId"]: c for c in self.post().json()["created"]}["u_201"]["batchId"]
        make_due(RecommendationBatch.objects.get(pk=batch_id))

        with self.assertLogs("events", level="INFO") as logs:
            body = self.client.get(f"{URL}/{batch_id}", **auth("u_201")).json()

        self.assertEqual((body["status"], body["origin"]), ("DONE", "SCHEDULED"))
        self.assertEqual(len(body["recommendations"]), 10)  # catálogo mock de 10 libros
        self.assertIn('"origin": "SCHEDULED"', logs.output[0])
