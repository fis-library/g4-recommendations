from django.contrib import admin

from recommendations.models import Preferences, Recommendation, RecommendationBatch, UserSignal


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


@admin.register(Preferences)
class PreferencesAdmin(admin.ModelAdmin):
    list_display = ("user_id", "personalization_enabled", "liked_genres", "excluded_genres", "languages", "updated_at")
    list_filter = ("personalization_enabled",)
    search_fields = ("user_id",)


@admin.register(UserSignal)
class UserSignalAdmin(admin.ModelAdmin):
    list_display = ("user_id", "book_id", "kind", "rating", "library_status", "source_event", "updated_at")
    list_filter = ("kind", "source_event")
    search_fields = ("user_id", "book_id")
