from django.conf import settings
from django.urls import path

from recommendations import views

urlpatterns = [
    path("recommendation-batches", views.BatchListView.as_view(), name="batch-list"),
    path("recommendation-batches/<str:batch_id>", views.BatchDetailView.as_view(), name="batch-detail"),
    path("recommendations", views.RecommendationListView.as_view(), name="recommendation-list"),
    path("recommendations/<str:rec_id>", views.RecommendationDetailView.as_view(), name="recommendation-detail"),
    path("preferences", views.PreferencesView.as_view(), name="preferences"),
    path("similar-books/<str:book_id>", views.SimilarBooksView.as_view(), name="similar-books"),
    path("trending", views.TrendingView.as_view(), name="trending"),
    path("recommendation-usage/me", views.MyUsageView.as_view(), name="recommendation-usage-me"),
]

if settings.ENABLE_DEV_ENDPOINTS:
    urlpatterns += [
        path("dev/events", views.DevEventView.as_view(), name="dev-events"),
        path("dev/recalculate", views.DevRecalculateView.as_view(), name="dev-recalculate"),
    ]
