"""
Vistas del micro de Recomendaciones. Todas son stubs (501) salvo la autenticación y los
permisos, que ya se aplican. Ver «Endpoints de la API» en el documento de requisitos.
"""

from common.stubs import stub
from common.views import BaseAPIView, InternalAPIView

TAG = "Recomendaciones"


class BatchListView(BaseAPIView):
    """/recommendation-batches"""

    get = stub(TAG, "Mis lotes, el más reciente primero", "FREQ-002")
    post = stub(TAG, "Pide un lote nuevo (202, asíncrono)", "FREQ-001, PREQ-001, PREQ-002")


class BatchDetailView(BaseAPIView):
    """/recommendation-batches/{batchId}"""

    get = stub(TAG, "Estado y contenido del lote", "FREQ-002")


class RecommendationListView(BaseAPIView):
    """/recommendations"""

    get = stub(TAG, "Mis recomendaciones con filtros", "FREQ-003, PREQ-004")


class RecommendationDetailView(BaseAPIView):
    """/recommendations/{recId}"""

    get = stub(TAG, "Detalle con motivo", "FREQ-004, PREQ-003")
    patch = stub(TAG, "Añadir a wishlist, descartar o no me interesa", "FREQ-005")
    delete = stub(TAG, "Elimina una recomendación", "FREQ-006")


class PreferencesView(BaseAPIView):
    """/preferences"""

    get = stub("Preferencias", "Mis preferencias", "FREQ-007")
    put = stub("Preferencias", "Guarda mis preferencias", "FREQ-007, PREQ-004")


class SimilarBooksView(BaseAPIView):
    """/similar-books/{bookId}"""

    public_methods = {"GET"}
    get = stub("Descubrir", "Libros parecidos", "FREQ-008, PREQ-005")


class TrendingView(BaseAPIView):
    """/trending?period=week|month&genre=&limit="""

    public_methods = {"GET"}
    get = stub("Descubrir", "Tendencias de la semana o del mes", "FREQ-009, PREQ-005")


class MyUsageView(BaseAPIView):
    """/recommendation-usage/me"""

    get = stub(TAG, "Uso del mes («te quedan 6 de 8»)", "FREQ-001, PREQ-001")


class DevEventView(InternalAPIView):
    """/dev/events (solo dummy): eventos de FREQ-011 y user.deleted"""

    post = stub("Interna", "Simula un evento entrante", "FREQ-011, FREQ-013")


class DevRecalculateView(InternalAPIView):
    """/dev/recalculate (solo dummy)"""

    post = stub("Interna", "Lanza a mano el recálculo automático", "FREQ-010, PREQ-006")
