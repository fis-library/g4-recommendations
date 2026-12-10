"""Modelos de preferencias y señales del perfil de gustos (IREQ-003, IREQ-004)."""

from django.db import IntegrityError
from django.test import TestCase

from recommendations.models import Preferences, UserSignal


class PreferencesModelTests(TestCase):
    def test_defaults(self):
        prefs = Preferences.objects.create(user_id="u_123")
        prefs.refresh_from_db()
        self.assertTrue(prefs.personalization_enabled)
        self.assertEqual((prefs.liked_genres, prefs.excluded_genres, prefs.languages), ([], [], []))
        self.assertIsNotNone(prefs.updated_at)

    def test_lists_round_trip(self):
        Preferences.objects.create(
            user_id="u_123",
            liked_genres=["Novela", "Realismo mágico"],
            excluded_genres=["Terror"],
            languages=["es", "en"],
        )
        prefs = Preferences.objects.get(user_id="u_123")
        self.assertEqual(prefs.liked_genres, ["Novela", "Realismo mágico"])
        self.assertEqual(prefs.excluded_genres, ["Terror"])
        self.assertEqual(prefs.languages, ["es", "en"])

    def test_one_per_user(self):
        Preferences.objects.create(user_id="u_123")
        with self.assertRaises(IntegrityError):
            Preferences.objects.create(user_id="u_123")


class UserSignalModelTests(TestCase):
    def test_one_per_user_book_and_kind(self):
        UserSignal.objects.create(user_id="u_123", book_id="bk_0001", kind="RATING", rating=4, source_event="review.created")
        with self.assertRaises(IntegrityError):
            UserSignal.objects.create(user_id="u_123", book_id="bk_0001", kind="RATING", rating=5, source_event="review.updated")

    def test_same_book_different_kinds_or_users(self):
        UserSignal.objects.create(user_id="u_123", book_id="bk_0001", kind="RATING", rating=4, source_event="review.created")
        UserSignal.objects.create(user_id="u_123", book_id="bk_0001", kind="COMPLETED", source_event="progress.completed")
        UserSignal.objects.create(user_id="u_201", book_id="bk_0001", kind="RATING", rating=2, source_event="review.created")
        self.assertEqual(UserSignal.objects.count(), 3)

    def test_update_or_create_overwrites(self):
        key = {"user_id": "u_123", "book_id": "bk_0001", "kind": "LIBRARY"}
        UserSignal.objects.update_or_create(**key, defaults={"library_status": "WANT_TO_READ", "source_event": "library.book.added"})
        UserSignal.objects.update_or_create(**key, defaults={"library_status": "READING", "source_event": "library.book.status.changed"})
        signal = UserSignal.objects.get(**key)
        self.assertEqual((signal.library_status, signal.source_event), ("READING", "library.book.status.changed"))
        self.assertEqual(UserSignal.objects.count(), 1)
