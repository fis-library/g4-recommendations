"""URLs del micro de Recomendaciones. Toda la API cuelga de /api/v1 (sin barra final)."""

from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/", include("common.urls")),
    path("api/v1/", include("recommendations.urls")),
]
