"""Preferencias (FREQ-007, PREQ-004)."""

from django.test import TestCase

from recommendations.models import UserSignal

USER = {"HTTP_AUTHORIZATION": "Bearer dummy-u_123"}


def put(client, data, plan="MEDIUM", **headers):
    return client.put("/api/v1/preferences", data, content_type="application/json",
                      HTTP_X_PLAN=plan, **{**USER, **headers})


class PreferencesAuthTests(TestCase):
    def test_requires_token(self):
        self.assertEqual(self.client.get("/api/v1/preferences").status_code, 401)
        self.assertEqual(self.client.put("/api/v1/preferences", {}, content_type="application/json").status_code, 401)

    def test_validation_before_saving(self):
        cases = [
            ({}, "personalizationEnabled"),
            ({"personalizationEnabled": True, "likedGenres": ["Ciencia ficción marciana"]}, "likedGenres"),
            ({"personalizationEnabled": True, "likedGenres": ["Novela"], "excludedGenres": ["novela"]},
             "excludedGenres"),
            ({"personalizationEnabled": True, "languages": ["español"]}, "languages"),
        ]
        for data, field in cases:
            with self.subTest(data=data):
                response = put(self.client, data)
                self.assertEqual(response.status_code, 400, response.content)
                self.assertEqual(response.json()["code"], "VALIDATION_ERROR")
                self.assertIn(field, response.json()["fields"])

    def test_basic_cannot_use_genres(self):
        response = put(self.client, {"personalizationEnabled": True, "likedGenres": ["Novela"]}, plan="BASIC")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["code"], "FEATURE_NOT_IN_PLAN")
        self.assertEqual(response.json()["feature"], "recommendationPreferences")


class PreferencesTests(TestCase):
    def test_defaults(self):
        response = self.client.get("/api/v1/preferences", **USER)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json(), {
            "personalizationEnabled": True, "likedGenres": [], "excludedGenres": [], "languages": [],
            "updatedAt": None,
        })

    def test_save_and_read(self):
        data = {"personalizationEnabled": True, "likedGenres": ["novela", "Realismo mágico"],
                "excludedGenres": ["Policiaca"], "languages": ["es", "en", "es"]}
        response = put(self.client, data)
        self.assertEqual(response.status_code, 200, response.content)
        body = response.json()
        # Géneros con su nombre exacto del catálogo y sin repetidos
        self.assertEqual(body["likedGenres"], ["Novela", "Realismo mágico"])
        self.assertEqual(body["languages"], ["es", "en"])
        self.assertIsNotNone(body["updatedAt"])
        self.assertEqual(self.client.get("/api/v1/preferences", **USER).json(), body)

    def test_put_replaces(self):
        put(self.client, {"personalizationEnabled": True, "likedGenres": ["Novela"]})
        body = put(self.client, {"personalizationEnabled": True}).json()
        self.assertEqual(body["likedGenres"], [])

    def test_basic_can_toggle_personalization(self):
        response = put(self.client, {"personalizationEnabled": False}, plan="BASIC")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertFalse(response.json()["personalizationEnabled"])

    def test_preferences_are_per_user(self):
        put(self.client, {"personalizationEnabled": True, "likedGenres": ["Novela"]})
        other = self.client.get("/api/v1/preferences", HTTP_AUTHORIZATION="Bearer dummy-u_201").json()
        self.assertEqual(other["likedGenres"], [])

    def test_disabling_personalization_deletes_own_signals(self):
        for user_id in ("u_123", "u_201"):
            UserSignal.objects.create(user_id=user_id, book_id="bk_0001", kind="COMPLETED",
                                      source_event="progress.completed")
        self.assertEqual(put(self.client, {"personalizationEnabled": False}, plan="BASIC").status_code, 200)
        self.assertEqual(list(UserSignal.objects.values_list("user_id", flat=True)), ["u_201"])
