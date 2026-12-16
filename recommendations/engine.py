"""
Motor de recomendación (FREQ-011). Versión dummy.

También da los libros parecidos (FREQ-008) y las tendencias (FREQ-009), no personalizados.
Los contadores de tendencias son valores fijos derivados del bookId hasta que lleguen los
eventos de Biblioteca y Reseñas (IREQ-005).

En la dummy:

- Usuario con datos (está en ``common/data/users.json``): estrategia PERSONALIZED. Candidatos
  del catálogo mock ordenados por una afinidad fija por (usuario, libro).
- Usuario sin datos: estrategia TRENDING (FREQ-009), los libros con mejor valoración externa.

Pendiente (FREQ-007, FREQ-011): quitar los libros que el usuario ya tiene y los de géneros
excluidos, y usar el perfil de gustos (UserSignal) en vez de la lista de usuarios mock. El
motor real (similitud del coseno, Elasticsearch...) queda para después.
"""

import hashlib
import zlib
from dataclasses import dataclass

from common.mock_data import books, get_book, get_user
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


# Pesos de la afinidad entre dos libros (suman 1)
GENRE_WEIGHT = 0.6
AUTHOR_WEIGHT = 0.3
LANGUAGE_WEIGHT = 0.1

PERIODS = ("week", "month")


def catalog_genres():
    """Géneros que existen en el catálogo (para validar preferencias)."""
    return sorted({genre for book in books().values() for genre in book.get("genres", [])})


def average_rating(book):
    """Valoración media mostrada en las tarjetas. Mock: la externa del fixture (futuro: Reseñas)."""
    return (book.get("externalRating") or {}).get("average")


def book_card(book_id):
    """Datos del libro para las tarjetas (futuro: Catálogo o el componente de G1)."""
    book = get_book(book_id)
    if book is None:
        return None
    return {
        "title": book["title"],
        "authors": book.get("authors", []),
        "genres": book.get("genres", []),
        "language": book.get("language"),
        "cover_url": book.get("coverUrl"),
    }


# --- Libros parecidos (FREQ-008) ---


def _jaccard(a, b):
    a, b = set(a), set(b)
    return len(a & b) / len(a | b) if a | b else 0.0


def affinity(book, other):
    """Afinidad 0-1 entre dos libros: géneros (Jaccard), autor compartido e idioma."""
    score = GENRE_WEIGHT * _jaccard(book.get("genres", []), other.get("genres", []))
    if set(book.get("authors", [])) & set(other.get("authors", [])):
        score += AUTHOR_WEIGHT
    if book.get("language") and book.get("language") == other.get("language"):
        score += LANGUAGE_WEIGHT
    return round(score, 2)


def similar_books(book_id, limit):
    """Libros más parecidos a ``book_id`` (sin él), de mayor a menor afinidad. None si no existe."""
    book = get_book(book_id)
    if book is None:
        return None
    candidates = []
    for other in books().values():
        if other["id"] == book_id:
            continue
        score = affinity(book, other)
        if score > 0:
            candidates.append({
                "book_id": other["id"],
                "title": other["title"],
                "authors": other.get("authors", []),
                "affinity": score,
            })
    candidates.sort(key=lambda c: (-c["affinity"], c["book_id"]))
    return candidates[:limit]


# --- Tendencias (FREQ-009) ---


def popularity(book):
    """
    Contadores de tendencias (IREQ-005). Mock: valores fijos derivados del bookId, para que
    la respuesta sea estable. Futuro: library.book.added y review.* actualizan estos contadores.
    """
    seed = zlib.crc32(book["id"].encode())
    added_week = 5 + seed % 60
    return {
        "average_rating": average_rating(book),
        "review_count": 20 + (seed >> 8) % 300,
        "added_this_week": added_week,
        "added_this_month": added_week * 4 + (seed >> 16) % 40,
    }


def trending(period="week", genre=None, limit=5):
    """Libros mejor valorados y más añadidos del periodo, opcionalmente de un género."""
    added_key = "added_this_month" if period == "month" else "added_this_week"
    rows = []
    for book in books().values():
        if genre and genre.casefold() not in {g.casefold() for g in book.get("genres", [])}:
            continue
        stats = popularity(book)
        rows.append({
            "book_id": book["id"],
            "title": book["title"],
            "authors": book.get("authors", []),
            "genres": book.get("genres", []),
            **stats,
            "_score": stats[added_key] * (stats["average_rating"] or 3.0),
        })
    rows.sort(key=lambda r: (-r["_score"], r["book_id"]))
    results = []
    for rank, row in enumerate(rows[:limit], start=1):
        row.pop("_score")
        results.append({"rank": rank, **row})
    return results
