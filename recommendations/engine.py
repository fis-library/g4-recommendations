"""
Motor de recomendación (FREQ-011). Versión dummy.

En la dummy:

- Usuario con datos (está en ``common/data/users.json``): estrategia PERSONALIZED. Candidatos
  del catálogo mock ordenados por una afinidad fija por (usuario, libro).
- Usuario sin datos: estrategia TRENDING (FREQ-009), los libros con mejor valoración externa.

Pendiente (FREQ-007, FREQ-011): quitar los libros que el usuario ya tiene y los de géneros
excluidos, y usar el perfil de gustos (UserSignal) en vez de la lista de usuarios mock. El
motor real (similitud del coseno, Elasticsearch...) queda para después.
"""

import hashlib
from dataclasses import dataclass

from common.mock_data import books, get_user
from recommendations.models import RecommendationBatch

GENERIC_GENRES = {"Novela"}


@dataclass(frozen=True)
class Candidate:
    book_id: str
    score: float
    reason_text: str
    reason_genre: str = ""
    reason_book_id: str = ""


def choose_strategy(user_id):
    """PERSONALIZED si hay datos del usuario; si no, TRENDING (FREQ-001: usuario nuevo)."""
    if get_user(user_id):
        return RecommendationBatch.Strategy.PERSONALIZED
    return RecommendationBatch.Strategy.TRENDING


def _fixed_affinity(user_id, book_id):
    """Afinidad estable entre 0.55 y 0.99 para que los datos de prueba no cambien entre llamadas."""
    digest = hashlib.sha256(f"{user_id}:{book_id}".encode()).digest()
    return round(0.55 + (digest[0] / 255) * 0.44, 2)


def _main_genre(book):
    specific = [g for g in book["genres"] if g not in GENERIC_GENRES]
    return (specific or book["genres"] or [""])[0]


def _personalized(user_id):
    candidates = []
    for book in books().values():
        genre = _main_genre(book)
        candidates.append(
            Candidate(
                book_id=book["id"],
                score=_fixed_affinity(user_id, book["id"]),
                reason_text=f"Porque te gusta el género {genre.lower()}." if genre else "",
                reason_genre=genre,
            )
        )
    return sorted(candidates, key=lambda c: (-c.score, c.book_id))


def _trending():
    rated = sorted(
        books().values(),
        key=lambda b: (-(b["externalRating"] or {}).get("average", 0), b["id"]),
    )
    return [
        Candidate(
            book_id=book["id"],
            score=round(max(0.5, 0.95 - i * 0.04), 2),
            reason_text="Es de los libros mejor valorados de la semana.",
        )
        for i, book in enumerate(rated)
    ]


def build_candidates(user_id, strategy, size):
    """Hasta ``size`` libros para el lote (el catálogo mock solo tiene 10)."""
    if strategy == RecommendationBatch.Strategy.PERSONALIZED:
        candidates = _personalized(user_id)
    else:
        candidates = _trending()
    return candidates[:size]
