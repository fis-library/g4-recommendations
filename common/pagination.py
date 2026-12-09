from rest_framework.pagination import LimitOffsetPagination


class DefaultLimitOffsetPagination(LimitOffsetPagination):
    """``?limit=20&offset=0`` → ``{count, next, previous, results}``."""

    default_limit = 20
    max_limit = 100
