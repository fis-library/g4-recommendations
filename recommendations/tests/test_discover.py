"""Libros parecidos (FREQ-008) y tendencias (FREQ-009). Públicos y sin modelos."""

from django.test import TestCase

from recommendations import engine


class SimilarBooksTests(TestCase):
    def test_similar_books(self):
        response = self.client.get("/api/v1/similar-books/bk_0001")
        self.assertEqual(response.status_code, 200, response.content)
        body = response.json()
        self.assertEqual(body["bookId"], "bk_0001")
        self.assertEqual(len(body["results"]), 3)  # SIMILAR_BOOKS_DEFAULT_LIMIT
        # Mismo autor y mismos géneros: Crónica de una muerte anunciada es la más parecida
        self.assertEqual(body["results"][0]["bookId"], "bk_0004")
        self.assertEqual(set(body["results"][0]), {"bookId", "title", "authors", "affinity"})
        affinities = [r["affinity"] for r in body["results"]]
        self.assertEqual(affinities, sorted(affinities, reverse=True))
        self.assertNotIn("bk_0001", [r["bookId"] for r in body["results"]])

    def test_limit(self):
        self.assertEqual(len(self.client.get("/api/v1/similar-books/bk_0001?limit=5").json()["results"]), 5)
        for limit in ("0", "21", "abc"):
            with self.subTest(limit=limit):
                response = self.client.get(f"/api/v1/similar-books/bk_0001?limit={limit}")
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()["code"], "VALIDATION_ERROR")

    def test_unknown_book(self):
        response = self.client.get("/api/v1/similar-books/bk_9999")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["code"], "BOOK_NOT_FOUND")

    def test_affinity_range(self):
        for result in engine.similar_books("bk_0007", 20):
            self.assertTrue(0 < result["affinity"] <= 1)


class TrendingTests(TestCase):
    def test_trending_week(self):
        response = self.client.get("/api/v1/trending")
        self.assertEqual(response.status_code, 200, response.content)
        body = response.json()
        self.assertEqual(body["period"], "week")
        self.assertEqual([r["rank"] for r in body["results"]], [1, 2, 3, 4, 5])
        first = body["results"][0]
        for key in ("bookId", "title", "authors", "averageRating", "reviewCount", "addedThisWeek"):
            self.assertIn(key, first)

    def test_trending_is_stable(self):
        self.assertEqual(self.client.get("/api/v1/trending").json(), self.client.get("/api/v1/trending").json())

    def test_period_month_and_limit(self):
        body = self.client.get("/api/v1/trending?period=month&limit=10").json()
        self.assertEqual((body["period"], len(body["results"])), ("month", 10))

    def test_genre_filter(self):
        body = self.client.get("/api/v1/trending?genre=misterio&limit=50").json()
        self.assertEqual({r["bookId"] for r in body["results"]}, {"bk_0007", "bk_0010"})

    def test_invalid_params(self):
        for query in ("period=year", "limit=0", "limit=51"):
            with self.subTest(query=query):
                response = self.client.get(f"/api/v1/trending?{query}")
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()["code"], "VALIDATION_ERROR")
