from rest_framework import serializers


class ErrorSerializer(serializers.Serializer):
    """Formato común de error (solo para la documentación OpenAPI)."""

    code = serializers.CharField()
    message = serializers.CharField()
