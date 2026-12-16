"""Mis recomendaciones (FREQ-003 a FREQ-006)."""

from datetime import timedelta
from unittest import mock

from django.test import TestCase
from django.utils import timezone

from recommendations.models import Recommendation, RecommendationBatch


def auth(user_id="u_123", plan="MEDIUM"):
    return {"HTTP_AUTHORIZATION": f"Bearer dummy-{user_id}", "HTTP_X_PLAN": plan}


class RecommendationAuthTests(TestCase):
    def test_requires_token(self):
        cases = [("get", "/api/v1/recommendations"), ("get", "/api/v1/recommendations/r_1"),
                 ("patch", "/api/v1/recommendations/r_1"), ("delete", "/api/v1/recommendations/r_1")]
        for method, path in cases:
            with self.subTest(method=method, path=path):
                response = getattr(self.client, method)(path, content_type="application/json")
                self.assertEqual(response.status_code, 401)

    def test_filters_need_plan(self):
        for query in ("genre=Novela", "language=es"):
            with self.subTest(query=query):
                response = self.client.get(f"/api/v1/recommendations?{query}", **auth(plan="BASIC"))
                self.assertEqual(response.status_code, 403)
                self.assertEqual(response.json()["feature"], "recommendationPreferences")

    def test_invalid_status(self):
        response = self.client.get("/api/v1/recommendations?status=MAYBE", **auth())
        self.assertEqual(response.status_code, 400)
        self.assertIn("status", response.json()["fields"])

    def test_invalid_response_status(self):
        for status in ("PENDING", "LOVED"):
            with self.subTest(status=status):
                response = self.client.patch("/api/v1/recommendations/r_1", {"status": status},
                                             content_type="application/json", **auth())
                self.assertEqual(response.status_code, 400)


class MyRecommendationsTests(TestCase):
    def setUp(self):
        now = timezone.now()
        self.old_batch = RecommendationBatch.objects.create(size=10, user_id="u_123", status="DONE",
                                                            created_at=now - timedelta(days=7))
        self.batch = RecommendationBatch.objects.create(size=10, user_id="u_123", status="DONE", created_at=now)
        self.other_batch = RecommendationBatch.objects.create(size=10, user_id="u_201", status="DONE", created_at=now)

        def rec(batch, book_id, score, **extra):
            return Recommendation.objects.create(batch=batch, user_id=batch.user_id, book_id=book_id,
                                                 score=score, status="PENDING", **extra)

        self.old = rec(self.old_batch, "bk_0002", 0.5)
        self.best = rec(self.batch, "bk_0004", 0.91, reason_text="Porque valoraste Cien años de soledad.",
                        reason_book_id="bk_0001", reason_genre="Realismo mágico")
        self.mystery = rec(self.batch, "bk_0007", 0.8)
        self.failing = rec(self.batch, "bk_0009", 0.7)  # bk_0009: Biblioteca no responde
        self.others = rec(self.other_batch, "bk_0003", 0.9)

    def url(self, rec=None):
        return f"/api/v1/recommendations/{rec.pk}" if rec else "/api/v1/recommendations"

    def patch(self, rec, status, **headers):
        return self.client.patch(self.url(rec), {"status": status}, content_type="application/json",
                                 **(headers or auth()))

    def test_list_latest_batch(self):
        response = self.client.get(self.url(), **auth())
        self.assertEqual(response.status_code, 200, response.content)
        body = response.json()
        self.assertEqual(body["count"], 3)
        self.assertEqual([r["bookId"] for r in body["results"]], ["bk_0004", "bk_0007", "bk_0009"])
        first = body["results"][0]
        self.assertEqual(first["book"]["title"], "Crónica de una muerte anunciada")
        self.assertEqual(first["averageRating"], 4.0)
        self.assertIsNone(first["reason"])  # MEDIUM
        self.assertTrue(first["reasonLocked"])

    def test_list_other_batch_and_filters(self):
        body = self.client.get(f"{self.url()}?batchId={self.old_batch.pk}", **auth()).json()
        self.assertEqual([r["bookId"] for r in body["results"]], ["bk_0002"])
        body = self.client.get(f"{self.url()}?genre=misterio", **auth()).json()
        self.assertEqual([r["bookId"] for r in body["results"]], ["bk_0007"])
        body = self.client.get(f"{self.url()}?batchId={self.other_batch.pk}", **auth()).json()
        self.assertEqual(body["count"], 0)  # el lote de otro usuario no se ve

    def test_list_without_batches(self):
        body = self.client.get(self.url(), **auth("u_999")).json()
        self.assertEqual((body["count"], body["results"]), (0, []))

    def test_list_completes_due_batch(self):
        """Un lote PENDING que ya ha cumplido el tiempo se completa al listar, sin pasar por /recommendation-batches."""
        RecommendationBatch.objects.create(size=5, user_id="u_202", created_at=timezone.now() - timedelta(minutes=1))
        self.assertEqual(self.client.get(self.url(), **auth("u_202")).json()["count"], 5)

    def test_pagination(self):
        body = self.client.get(f"{self.url()}?limit=2", **auth()).json()
        self.assertEqual((body["count"], len(body["results"])), (3, 2))
        self.assertIsNotNone(body["next"])

    def test_detail_reason_by_plan(self):
        body = self.client.get(self.url(self.best), **auth(plan="ADVANCED")).json()
        self.assertEqual(body["reason"], {"text": "Porque valoraste Cien años de soledad.",
                                          "basedOnBookId": "bk_0001", "basedOnGenre": "Realismo mágico"})
        self.assertFalse(body["reasonLocked"])
        body = self.client.get(self.url(self.best), **auth(plan="BASIC")).json()
        self.assertEqual((body["reason"], body["reasonLocked"]), (None, True))

    def test_detail_of_other_user_is_not_found(self):
        response = self.client.get(self.url(self.others), **auth())
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["code"], "RECOMMENDATION_NOT_FOUND")

    @mock.patch("recommendations.services.add_to_wishlist")
    def test_accept_adds_to_wishlist(self, add_to_wishlist):
        response = self.patch(self.best, "ACCEPTED")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["status"], "ACCEPTED")
        self.assertIsNotNone(response.json()["respondedAt"])
        add_to_wishlist.assert_called_once()

    @mock.patch("recommendations.services.add_to_wishlist")
    def test_dismiss_does_not_touch_wishlist(self, add_to_wishlist):
        for rec, status in ((self.best, "DISMISSED"), (self.mystery, "NOT_INTERESTED")):
            with self.subTest(status=status):
                self.assertEqual(self.patch(rec, status).json()["status"], status)
        add_to_wishlist.assert_not_called()

    def test_already_responded(self):
        self.patch(self.best, "DISMISSED")
        response = self.patch(self.best, "ACCEPTED")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["code"], "ALREADY_RESPONDED")

    def test_library_down_keeps_pending(self):
        response = self.patch(self.failing, "ACCEPTED")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["code"], "DEPENDENCY_UNAVAILABLE")
        self.failing.refresh_from_db()
        self.assertEqual(self.failing.status, "PENDING")

    def test_delete(self):
        self.assertEqual(self.client.delete(self.url(self.best), **auth()).status_code, 204)
        self.assertEqual(self.client.get(self.url(self.best), **auth()).status_code, 404)
        self.assertEqual(self.client.delete(self.url(self.others), **auth()).status_code, 404)
