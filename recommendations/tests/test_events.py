"""POST /dev/events: eventos entrantes simulados (FREQ-011 perfil de gustos, FREQ-013 usuario eliminado)."""

from django.test import TestCase

from recommendations.models import Preferences, Recommendation, RecommendationBatch, UserSignal

URL = "/api/v1/dev/events"


class DevEventsTests(TestCase):
    def send(self, event_type, data):
        return self.client.post(URL, {"type": event_type, "data": data}, content_type="application/json")

    def signal(self, kind, user_id="u_123", book_id="bk_0001"):
        return UserSignal.objects.filter(user_id=user_id, book_id=book_id, kind=kind).first()

    # Validación

    def test_no_token_needed_and_accepted(self):
        response = self.send("progress.completed", {"userId": "u_123", "bookId": "bk_0003"})
        self.assertEqual(response.status_code, 202, response.content)
        self.assertEqual(
            response.json(), {"type": "progress.completed", "result": "SIGNAL_SAVED", "kind": "COMPLETED"}
        )

    def test_unknown_type(self):
        response = self.send("book.read", {"userId": "u_123"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "VALIDATION_ERROR")
        self.assertIn("type", response.json()["fields"])

    def test_missing_body_fields(self):
        response = self.client.post(URL, {}, content_type="application/json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(set(response.json()["fields"]), {"type", "data"})

    def test_missing_data_fields_are_reported_in_camel_case(self):
        response = self.send("review.created", {"userId": "u_123"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(set(response.json()["fields"]), {"data.bookId", "data.rating"})

    def test_rating_out_of_range(self):
        response = self.send("review.created", {"userId": "u_123", "bookId": "bk_0001", "rating": 6})
        self.assertEqual(response.status_code, 400)
        self.assertIn("data.rating", response.json()["fields"])

    def test_extra_data_fields_are_ignored(self):
        response = self.send("progress.completed", {"userId": "u_123", "bookId": "bk_0003", "pages": 300})
        self.assertEqual(response.status_code, 202)

    # Reseñas → RATING

    def test_review_created_then_updated_overwrites_rating(self):
        self.send("review.created", {"userId": "u_123", "bookId": "bk_0001", "rating": 4, "reviewId": "rv_1"})
        self.send("review.updated", {"userId": "u_123", "bookId": "bk_0001", "rating": 2})

        signal = self.signal("RATING")
        self.assertEqual((signal.rating, signal.source_event), (2, "review.updated"))
        self.assertEqual(UserSignal.objects.count(), 1)

    def test_review_deleted_removes_only_that_rating(self):
        self.send("review.created", {"userId": "u_123", "bookId": "bk_0001", "rating": 4})
        self.send("progress.completed", {"userId": "u_123", "bookId": "bk_0001"})

        response = self.send("review.deleted", {"userId": "u_123", "bookId": "bk_0001"})

        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json()["result"], "SIGNAL_DELETED")
        self.assertEqual(response.json()["deleted"], 1)
        self.assertIsNone(self.signal("RATING"))
        self.assertIsNotNone(self.signal("COMPLETED"))

    def test_review_deleted_without_signal_is_ok(self):
        response = self.send("review.deleted", {"userId": "u_123", "bookId": "bk_0001"})
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json()["deleted"], 0)

    # Biblioteca → LIBRARY

    def test_library_added_then_status_changed(self):
        self.send("library.book.added", {"userId": "u_123", "bookId": "bk_0001"})
        self.assertEqual(self.signal("LIBRARY").library_status, "")

        self.send("library.book.status.changed", {"userId": "u_123", "bookId": "bk_0001", "status": "READING"})

        signal = self.signal("LIBRARY")
        self.assertEqual((signal.library_status, signal.source_event), ("READING", "library.book.status.changed"))
        self.assertEqual(UserSignal.objects.count(), 1)

    def test_library_status_changed_requires_status(self):
        response = self.send("library.book.status.changed", {"userId": "u_123", "bookId": "bk_0001"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("data.status", response.json()["fields"])

    # Catálogo (pendiente de IREQ-005)

    def test_catalog_created_and_updated_are_logged_only(self):
        for event_type in ["catalog.book.created", "catalog.book.updated"]:
            with self.subTest(event_type=event_type), self.assertLogs("events", level="INFO") as logs:
                response = self.send(event_type, {"bookId": "bk_0011", "title": "Nada"})
                self.assertEqual(response.status_code, 202)
                self.assertEqual(response.json()["result"], "LOGGED_ONLY")
                self.assertTrue(any("IREQ-005" in line for line in logs.output))
        self.assertEqual(UserSignal.objects.count(), 0)

    def test_catalog_deleted_removes_signals_of_that_book(self):
        self.send("review.created", {"userId": "u_123", "bookId": "bk_0001", "rating": 4})
        self.send("progress.completed", {"userId": "u_201", "bookId": "bk_0001"})
        self.send("progress.completed", {"userId": "u_123", "bookId": "bk_0002"})

        response = self.send("catalog.book.deleted", {"bookId": "bk_0001"})

        self.assertEqual(response.json(), {"type": "catalog.book.deleted", "result": "SIGNALS_DELETED", "deleted": 2})
        self.assertEqual(list(UserSignal.objects.values_list("book_id", flat=True)), ["bk_0002"])

    # Usuario eliminado (FREQ-013)

    def test_user_deleted_removes_all_user_data(self):
        batch = RecommendationBatch.objects.create(user_id="u_123", size=5, status="DONE")
        Recommendation.objects.create(batch=batch, user_id="u_123", book_id="bk_0001", score=0.9)
        Recommendation.objects.create(batch=batch, user_id="u_123", book_id="bk_0002", score=0.8)
        Preferences.objects.create(user_id="u_123", liked_genres=["Novela"])
        self.send("review.created", {"userId": "u_123", "bookId": "bk_0001", "rating": 4})

        other_batch = RecommendationBatch.objects.create(user_id="u_201", size=5, status="DONE")
        Recommendation.objects.create(batch=other_batch, user_id="u_201", book_id="bk_0001", score=0.9)
        Preferences.objects.create(user_id="u_201")
        self.send("review.created", {"userId": "u_201", "bookId": "bk_0001", "rating": 5})

        response = self.send("user.deleted", {"userId": "u_123"})

        self.assertEqual(response.status_code, 202)
        self.assertEqual(
            response.json(),
            {
                "type": "user.deleted",
                "result": "USER_DATA_DELETED",
                "deleted": {"recommendations": 2, "batches": 1, "preferences": 1, "signals": 1},
            },
        )
        for model in [RecommendationBatch, Recommendation, Preferences, UserSignal]:
            with self.subTest(model=model.__name__):
                self.assertFalse(model.objects.filter(user_id="u_123").exists())
                self.assertTrue(model.objects.filter(user_id="u_201").exists())

    def test_user_deleted_without_data(self):
        response = self.send("user.deleted", {"userId": "u_999"})
        self.assertEqual(response.status_code, 202)
        self.assertEqual(
            response.json()["deleted"], {"recommendations": 0, "batches": 0, "preferences": 0, "signals": 0}
        )
