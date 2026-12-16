"""
Vistas del micro de Recomendaciones. Ver «Endpoints de la API» en el documento de requisitos.
"""

from django.urls import reverse
from drf_spectacular.utils import OpenApiExample, OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.response import Response

from common.exceptions import ApiError
from common.pagination import DefaultLimitOffsetPagination
from common.plans import require_feature
from common.serializers import ErrorSerializer
from common.views import BaseAPIView, InternalAPIView
from recommendations import engine, services
from recommendations.event_handlers import EVENT_TYPES, handle_event
from recommendations.models import Recommendation
from recommendations.serializers import (
    BatchCreatedSerializer,
    BatchDetailSerializer,
    BatchSerializer,
    DevEventResultSerializer,
    DevEventSerializer,
    PaginatedBatchListSerializer,
    PreferencesSerializer,
    RecalculateResultSerializer,
    RecommendationQuerySerializer,
    RecommendationResponseSerializer,
    RecommendationSerializer,
    RecommendationUsageSerializer,
    SimilarBooksQuerySerializer,
    SimilarBooksSerializer,
    TrendingQuerySerializer,
    TrendingSerializer,
)

TAG = "Recomendaciones"
PREFERENCES_LABEL = "Las preferencias de género e idioma"


def error(description):
    return OpenApiResponse(ErrorSerializer, description=description)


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

    @extend_schema(
        tags=[TAG],
        summary="Mis recomendaciones con filtros",
        description="FREQ-003. Por defecto, las del último lote terminado, de mayor a menor afinidad. "
        "Filtrar por genre o language exige MEDIUM o ADVANCED (PREQ-004). Sin lotes responde una lista "
        "vacía y el frontend pide /trending. reason solo se rellena en ADVANCED.",
        parameters=[
            OpenApiParameter("status", str, enum=Recommendation.Status.values),
            OpenApiParameter("batchId", str, description="Por defecto, el último lote terminado"),
            OpenApiParameter("genre", str),
            OpenApiParameter("language", str, description="ISO 639-1"),
            OpenApiParameter("limit", int),
            OpenApiParameter("offset", int),
        ],
        responses={
            200: RecommendationSerializer(many=True),
            400: error("VALIDATION_ERROR"),
            401: error("UNAUTHENTICATED"),
            403: error("FEATURE_NOT_IN_PLAN (recommendationPreferences)"),
        },
    )
    def get(self, request):
        query = RecommendationQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        params = query.validated_data
        if params.get("genre") or params.get("language"):
            require_feature(request, "recommendationPreferences", "Filtrar por género o idioma")

        recommendations = services.list_recommendations(
            request.user,
            status_filter=params.get("status"),
            batch_id=params.get("batchId"),
            genre=params.get("genre"),
            language=params.get("language"),
        )
        paginator = DefaultLimitOffsetPagination()
        page = paginator.paginate_queryset(recommendations, request, view=self)
        data = [services.recommendation_dict(rec, request) for rec in page]
        return paginator.get_paginated_response(RecommendationSerializer(data, many=True).data)


class RecommendationDetailView(BaseAPIView):
    """/recommendations/{recId}"""

    @extend_schema(
        tags=[TAG],
        summary="Detalle con motivo",
        description="FREQ-004. El motivo (reason) solo se ve en ADVANCED (PREQ-003); en BASIC y MEDIUM "
        "reason es null y reasonLocked true, para que el frontend muestre «en ADVANCED».",
        responses={200: RecommendationSerializer, 401: error("UNAUTHENTICATED"), 404: error("RECOMMENDATION_NOT_FOUND")},
    )
    def get(self, request, rec_id):
        rec = services.get_recommendation(request.user, rec_id)
        return Response(RecommendationSerializer(services.recommendation_dict(rec, request)).data)

    @extend_schema(
        tags=[TAG],
        summary="Añadir a wishlist, descartar o no me interesa",
        description="FREQ-005. Solo si está PENDING. ACCEPTED añade el libro a la wishlist de Biblioteca "
        "(mock: log; bk_0009 simula que Biblioteca no responde y devuelve 503 sin cambiar el estado).",
        request=RecommendationResponseSerializer,
        responses={
            200: RecommendationSerializer,
            400: error("VALIDATION_ERROR"),
            401: error("UNAUTHENTICATED"),
            404: error("RECOMMENDATION_NOT_FOUND"),
            409: error("ALREADY_RESPONDED"),
            503: error("DEPENDENCY_UNAVAILABLE (Biblioteca)"),
        },
    )
    def patch(self, request, rec_id):
        serializer = RecommendationResponseSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        rec = services.respond(request.user, rec_id, serializer.validated_data["status"])
        return Response(RecommendationSerializer(services.recommendation_dict(rec, request)).data)

    @extend_schema(
        tags=[TAG],
        summary="Elimina una recomendación",
        description="FREQ-006.",
        request=None,
        responses={204: None, 401: error("UNAUTHENTICATED"), 404: error("RECOMMENDATION_NOT_FOUND")},
    )
    def delete(self, request, rec_id):
        services.delete_recommendation(request.user, rec_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


class PreferencesView(BaseAPIView):
    """/preferences"""

    @extend_schema(
        tags=["Preferencias"],
        summary="Mis preferencias",
        description="FREQ-007. Si nunca se han guardado, valores por defecto (personalización activa y "
        "listas vacías, updatedAt null).",
        responses={200: PreferencesSerializer, 401: error("UNAUTHENTICATED")},
    )
    def get(self, request):
        return Response(PreferencesSerializer(services.get_preferences(request.user)).data)

    @extend_schema(
        tags=["Preferencias"],
        summary="Guarda mis preferencias",
        description="FREQ-007 y PREQ-004. Reemplaza las preferencias (las listas que falten quedan vacías). "
        "Géneros e idiomas exigen MEDIUM o ADVANCED; activar o desactivar la personalización se permite "
        "en todos los planes. Desactivarla borra el perfil de gustos.",
        request=PreferencesSerializer,
        responses={
            200: PreferencesSerializer,
            400: error("VALIDATION_ERROR (género que no existe o en las dos listas)"),
            401: error("UNAUTHENTICATED"),
            403: error("FEATURE_NOT_IN_PLAN (recommendationPreferences)"),
        },
    )
    def put(self, request):
        serializer = PreferencesSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if services.uses_plan_preferences(data):
            require_feature(request, "recommendationPreferences", PREFERENCES_LABEL)
        return Response(PreferencesSerializer(services.save_preferences(request.user, data)).data)


class SimilarBooksView(BaseAPIView):
    """/similar-books/{bookId}"""

    public_methods = {"GET"}

    @extend_schema(
        tags=["Descubrir"],
        summary="Libros parecidos",
        description="FREQ-008 y PREQ-005 (todos los planes). Por similitud de géneros, autores e idioma, "
        "con % de afinidad (0-1). No es personalizado.",
        parameters=[OpenApiParameter("limit", int, description="1-20, por defecto 3")],
        responses={200: SimilarBooksSerializer, 400: error("VALIDATION_ERROR"), 404: error("BOOK_NOT_FOUND")},
    )
    def get(self, request, book_id):
        query = SimilarBooksQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        results = engine.similar_books(book_id, query.validated_data["limit"])
        if results is None:
            raise ApiError(status.HTTP_404_NOT_FOUND, "BOOK_NOT_FOUND", "El libro no existe.")
        return Response(SimilarBooksSerializer({"book_id": book_id, "results": results}).data)


class TrendingView(BaseAPIView):
    """/trending?period=week|month&genre=&limit="""

    public_methods = {"GET"}

    @extend_schema(
        tags=["Descubrir"],
        summary="Tendencias de la semana o del mes",
        description="FREQ-009 y PREQ-005 (todos los planes). Los libros mejor valorados y más añadidos "
        "del periodo. Respaldo para usuarios nuevos y cuando falla el recomendador.",
        parameters=[
            OpenApiParameter("period", str, enum=list(engine.PERIODS), description="Por defecto week"),
            OpenApiParameter("genre", str),
            OpenApiParameter("limit", int, description="1-50, por defecto 5"),
        ],
        responses={200: TrendingSerializer, 400: error("VALIDATION_ERROR")},
    )
    def get(self, request):
        query = TrendingQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        params = query.validated_data
        results = engine.trending(params["period"], params.get("genre"), params["limit"])
        return Response(TrendingSerializer({"period": params["period"], "results": results}).data)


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

    @extend_schema(
        tags=["Interna"],
        summary="Simula un evento entrante",
        description=(
            "Requisitos: FREQ-011, FREQ-013. Solo en la dummy, sustituye a Pub/Sub. Tipos: "
            + ", ".join(f"`{t}`" for t in EVENT_TYPES)
            + ". Los de reseñas, biblioteca y lecturas guardan o borran señales del perfil de "
            "gustos; `user.deleted` borra lotes, recomendaciones, preferencias y señales del "
            "usuario; `catalog.book.created/updated` solo se registran en el log y "
            "`catalog.book.deleted` borra las señales del libro (pendiente de IREQ-005)."
        ),
        request=DevEventSerializer,
        responses={
            202: DevEventResultSerializer,
            400: OpenApiResponse(ErrorSerializer, description="VALIDATION_ERROR (tipo desconocido o data incompleto)"),
        },
        examples=[
            OpenApiExample(
                "Lectura completada",
                request_only=True,
                value={"type": "progress.completed", "data": {"userId": "u_123", "bookId": "bk_0003"}},
            ),
            OpenApiExample(
                "Reseña creada",
                request_only=True,
                value={"type": "review.created", "data": {"userId": "u_123", "bookId": "bk_0001", "rating": 4}},
            ),
            OpenApiExample(
                "Usuario eliminado",
                request_only=True,
                value={"type": "user.deleted", "data": {"userId": "u_123"}},
            ),
        ],
    )
    def post(self, request):
        serializer = DevEventSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = handle_event(serializer.validated_data["type"], serializer.validated_data["data"])
        return Response(result, status=status.HTTP_202_ACCEPTED)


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
