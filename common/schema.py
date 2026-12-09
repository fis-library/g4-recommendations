"""Ajustes de OpenAPI (drf-spectacular) para la auth dummy y los operationId."""

import re

from drf_spectacular.extensions import OpenApiAuthenticationExtension
from drf_spectacular.openapi import AutoSchema as SpectacularAutoSchema


class DummyTokenScheme(OpenApiAuthenticationExtension):
    """Muestra «Authorize» en Swagger con ``Bearer dummy-<userId>``."""

    target_class = "common.authentication.DummyTokenAuthentication"
    name = "dummyBearer"

    def get_security_definition(self, auto_schema):
        return {
            "type": "http",
            "scheme": "bearer",
            "description": "Token dummy: `dummy-<userId>`, por ejemplo `dummy-u_123`.",
        }


class AutoSchema(SpectacularAutoSchema):
    """operationId a partir de la vista: ReviewListView + GET → ``reviewListGet``."""

    def get_operation_id(self):
        name = re.sub(r"View$", "", self.view.__class__.__name__)
        return name[0].lower() + name[1:] + self.method.capitalize()
