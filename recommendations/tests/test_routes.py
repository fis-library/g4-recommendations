"""Todas las rutas están implementadas (ninguna responde 501) y las de usuario exigen token."""

from django.test import TestCase

USER = {"HTTP_AUTHORIZATION": "Bearer dummy-u_123"}

# (método, ruta, ¿requiere token?)
ROUTES = [
    ("get", "/api/v1/recommendations?status=PENDING", True),
    ("get", "/api/v1/recommendations/r_1", True),
    ("patch", "/api/v1/recommendations/r_1", True),
    ("delete", "/api/v1/recommendations/r_1", True),
    ("get", "/api/v1/preferences", True),
    ("put", "/api/v1/preferences", True),
    ("get", "/api/v1/similar-books/bk_0001?limit=3", False),
    ("get", "/api/v1/trending?period=week", False),
]


class RouteTests(TestCase):
    def call(self, method, path, **headers):
        return getattr(self.client, method)(path, data={}, content_type="application/json", **headers)

    def test_no_route_is_a_stub(self):
        for method, path, _ in ROUTES:
            with self.subTest(method=method, path=path):
                response = self.call(method, path, **USER)
                self.assertNotEqual(response.status_code, 501, response.content)

    def test_public_routes_work_without_token(self):
        for method, path, needs_user in ROUTES:
            if needs_user:
                continue
            with self.subTest(method=method, path=path):
                self.assertEqual(self.call(method, path).status_code, 200)

    def test_user_routes_require_token(self):
        for method, path, needs_user in ROUTES:
            if not needs_user:
                continue
            with self.subTest(method=method, path=path):
                response = self.call(method, path)
                self.assertEqual(response.status_code, 401)
                self.assertEqual(response.json()["code"], "UNAUTHENTICATED")
