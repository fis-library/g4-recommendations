from django.contrib import admin

from recommendations.models import Recommendation, RecommendationBatch


class RecommendationInline(admin.TabularInline):
    model = Recommendation
    extra = 0
    fields = ("id", "book_id", "score", "status", "reason_text")
    readonly_fields = ("id",)


@admin.register(RecommendationBatch)
class RecommendationBatchAdmin(admin.ModelAdmin):
    list_display = ("id", "user_id", "status", "size", "origin", "strategy", "created_at", "finished_at")
    list_filter = ("status", "origin", "strategy")
    search_fields = ("id", "user_id")
    inlines = [RecommendationInline]


@admin.register(Recommendation)
class RecommendationAdmin(admin.ModelAdmin):
    list_display = ("id", "batch", "user_id", "book_id", "score", "status", "created_at")
    list_filter = ("status",)
    search_fields = ("id", "user_id", "book_id")
