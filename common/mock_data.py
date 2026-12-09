"""
Datos fijos que simulan otros micros mientras no hablamos con ellos.

- ``data/books.json``: Catálogo (G1), libros bk_0001..bk_0010 (+ valoración externa simulada).
- ``data/users.json``: Autenticación (G1), usuarios de prueba con su alias.
"""

import json
from functools import lru_cache
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent / "data"


def _load(name):
    with open(DATA_DIR / name, encoding="utf-8") as fh:
        return json.load(fh)


@lru_cache
def books():
    return {book["id"]: book for book in _load("books.json")}


@lru_cache
def users():
    return {user["id"]: user for user in _load("users.json")}


def get_book(book_id):
    """Libro del catálogo mock o ``None`` (futuro: GET /api/v1/books/{bookId} de Catálogo)."""
    return books().get(book_id)


def book_exists(book_id):
    return book_id in books()


def get_user(user_id):
    return users().get(user_id)
