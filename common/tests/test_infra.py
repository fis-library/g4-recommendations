"""Tests de la infraestructura común (iguales en los dos micros)."""

from datetime import date

from django.test import SimpleTestCase, TestCase
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.test import APIRequestFactory

from common.authentication import DummyTokenAuthentication
from common.exceptions import ApiError
from common.plans import get_plan, next_renewal_date


class HealthTests(TestCase):
    def test_health(self):
        response = self.client.get("/api/v1/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_ready_with_mongo(self):
        response = self.client.get("/api/v1/ready")
        self.assertEqual(response.status_code, 200)

    def test_openapi_schema(self):
        response = self.client.get("/api/v1/schema", HTTP_ACCEPT="application/json")
        self.assertEqual(response.status_code, 200)

    def test_swagger_ui(self):
        self.assertEqual(self.client.get("/api/v1/docs").status_code, 200)


class DummyTokenTests(SimpleTestCase):
    factory = APIRequestFactory()
    auth = DummyTokenAuthentication()

    def test_no_header_is_anonymous(self):
        self.assertIsNone(self.auth.authenticate(self.factory.get("/")))

    def test_known_user_gets_alias(self):
        user, _ = self.auth.authenticate(self.factory.get("/", HTTP_AUTHORIZATION="Bearer dummy-u_123"))
        self.assertEqual((user.id, user.alias), ("u_123", "lector_34"))

    def test_unknown_user_alias_is_id(self):
        user, _ = self.auth.authenticate(self.factory.get("/", HTTP_AUTHORIZATION="Bearer dummy-u_999"))
        self.assertEqual(user.alias, "u_999")

    def test_bad_token(self):
        for header in ["Bearer abc", "Bearer dummy-", "Token dummy-u_123", "Bearer"]:
            with self.subTest(header=header), self.assertRaises(AuthenticationFailed):
                self.auth.authenticate(self.factory.get("/", HTTP_AUTHORIZATION=header))


class PlanTests(SimpleTestCase):
    factory = APIRequestFactory()

    def test_default_plan(self):
        self.assertEqual(get_plan(self.factory.get("/")), "BASIC")

    def test_plan_header_case_insensitive(self):
        self.assertEqual(get_plan(self.factory.get("/", HTTP_X_PLAN="advanced")), "ADVANCED")

    def test_unknown_plan(self):
        with self.assertRaises(ApiError) as ctx:
            get_plan(self.factory.get("/", HTTP_X_PLAN="GOLD"))
        self.assertEqual(ctx.exception.code, "VALIDATION_ERROR")

    def test_renewal_date(self):
        self.assertEqual(next_renewal_date(date(2026, 12, 8)), date(2027, 1, 1))
        self.assertEqual(next_renewal_date(date(2026, 3, 31)), date(2026, 4, 1))
