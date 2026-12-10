"""
Vistas del micro de Recomendaciones. Las que siguen como ``stub(...)`` responden 501 (tras
aplicar autenticación y permisos). Ver «Endpoints de la API» en el documento de requisitos.
"""

from django.urls import reverse
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.response import Response

from common.pagination import DefaultLimitOffsetPagination
from common.serializers import ErrorSerializer
from common.stubs import stub
from common.views import BaseAPIView, InternalAPIView
from recommendations import services
from recommendations.serializers import (
    BatchCreatedSerializer,
    BatchDetailSerializer,
    BatchSerializer,
    PaginatedBatchListSerializer,
    RecalculateResultSerializer,
    RecommendationUsageSerializer,
)

TAG = "Recomendaciones"


class BatchListView(BaseAPIView):
    """/recommendation-batches"""

    @extend_schema(
        tags=[TAG],
        summary="Mis lotes, el más reciente primero",
        description="Requisitos: FREQ-002. Lista paginada de lotes, sin el array `recommendations`.",
        parameters=[
            OpenApiParameter("limit", int, description="Por defecto 20, máximo 100"),
            OpenApiParameter("offset", int, description="Por defecto 0"),
        ],
        responses={
            200: PaginatedBatchListSerializer,
            401: OpenApiResponse(ErrorSerializer, description="UNAUTHENTICATED"),
        },
    )
    def get(self, request):
        paginator = DefaultLimitOffsetPagination()
        page = paginator.paginate_queryset(services.list_batches(request.user.id), request, view=self)
        return paginator.get_paginated_response(BatchSerializer(page, many=True).data)

    @extend_schema(
        tags=[TAG],
        summary="Pide un lote nuevo (202, asíncrono)",
        description=(
            "Requisitos: FREQ-001, PREQ-001, PREQ-002. Sin cuerpo. El lote se calcula en segundo "
            "plano: se responde 202 con el lote PENDING y la cabecera `Location`. En la dummy pasa "
            "a DONE a los `BATCH_DELAY_SECONDS` (al primer GET pasado ese tiempo) y publica "
            "`recommendation.batch.ready`. El tamaño depende del plan."
        ),
        request=None,
        responses={
            202: BatchCreatedSerializer,
            401: OpenApiResponse(ErrorSerializer, description="UNAUTHENTICATED"),
            403: OpenApiResponse(ErrorSerializer, description="USAGE_LIMIT_EXCEEDED (maxRecommendationBatches)"),
            409: OpenApiResponse(ErrorSerializer, description="BATCH_IN_PROGRESS, con batchId del lote en curso"),
        },
    )
    def post(self, request):
        batch = services.request_batch(request)
        location = reverse("batch-detail", kwargs={"batch_id": batch.id})
        return Response(
            BatchCreatedSerializer(batch).data,
            status=status.HTTP_202_ACCEPTED,
            headers={"Location": location},
        )


class BatchDetailView(BaseAPIView):
    """/recommendation-batches/{batchId}"""

    @extend_schema(
        tags=[TAG],
        summary="Estado y contenido del lote",
        description=(
            "Requisitos: FREQ-002. `status` es PENDING, DONE o FAILED; `strategy` es PERSONALIZED "
            "o TRENDING; `origin` es USER o SCHEDULED. Mientras está PENDING, `recommendations` "
            "va vacío."
        ),
        responses={
            200: BatchDetailSerializer,
            401: OpenApiResponse(ErrorSerializer, description="UNAUTHENTICATED"),
            404: OpenApiResponse(ErrorSerializer, description="BATCH_NOT_FOUND (también si es de otro usuario)"),
        },
    )
    def get(self, request, batch_id):
        batch = services.get_batch(request.user.id, batch_id)
        return Response(BatchDetailSerializer(batch).data)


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

    @extend_schema(
        tags=[TAG],
        summary="Uso del mes («te quedan 6 de 8»)",
        description=(
            "Requisitos: FREQ-001, PREQ-001, PREQ-002. Lotes pedidos este mes frente al máximo del "
            "plan (`X-Plan`) y tamaño de lote. Los lotes del recálculo automático no cuentan. "
            "En el futuro lo dará SPACE."
        ),
        responses={
            200: RecommendationUsageSerializer,
            400: OpenApiResponse(ErrorSerializer, description="VALIDATION_ERROR (X-Plan desconocido)"),
            401: OpenApiResponse(ErrorSerializer, description="UNAUTHENTICATED"),
        },
    )
    def get(self, request):
        return Response(RecommendationUsageSerializer(services.monthly_usage(request)).data)


class DevEventView(InternalAPIView):
    """/dev/events (solo dummy): eventos de FREQ-011 y user.deleted"""

    post = stub("Interna", "Simula un evento entrante", "FREQ-011, FREQ-013")


class DevRecalculateView(InternalAPIView):
    """/dev/recalculate (solo dummy)"""

    @extend_schema(
        tags=["Interna"],
        summary="Lanza a mano el recálculo automático",
        description=(
            "Requisitos: FREQ-010, PREQ-006. Solo en la dummy. Sin cuerpo. Crea un lote SCHEDULED "
            "para cada usuario de prueba con plan MEDIUM o ADVANCED (plan de `users.json`). No "
            "consume el límite mensual. Se salta a quien ya tiene un lote en curso."
        ),
        request=None,
        responses={202: RecalculateResultSerializer},
    )
    def post(self, request):
        result = services.recalculate_scheduled()
        return Response(RecalculateResultSerializer(result).data, status=status.HTTP_202_ACCEPTED)
