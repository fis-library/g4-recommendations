from django.apps import AppConfig


class CommonConfig(AppConfig):
    """Infraestructura compartida: auth dummy, planes, errores, eventos, health."""

    name = "common"
    default_auto_field = "django_mongodb_backend.fields.ObjectIdAutoField"

    def ready(self):
        from common import schema  # noqa: F401 - registra la extensión OpenAPI de la auth dummy
