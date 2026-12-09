"""
Modelos del micro de Recomendaciones (colecciones de MongoDB). Pendiente de implementar.

- IREQ-001 ``RecommendationBatch``: userId, status (PENDING / DONE / FAILED), size,
  origin (USER / SCHEDULED), strategy (PERSONALIZED / TRENDING), createdAt, finishedAt.
- IREQ-002 ``Recommendation``: batch, userId, bookId, score (0-1), motivo (texto, libro o
  género que lo origina), status (PENDING / ACCEPTED / DISMISSED / NOT_INTERESTED),
  createdAt, respondedAt.
- IREQ-003 ``Preferences``: userId (único), personalizationEnabled, likedGenres,
  excludedGenres, languages (listas), updatedAt.
- IREQ-004 ``UserSignal``: perfil de gustos alimentado por eventos (valoraciones, biblioteca,
  lecturas completadas).
- IREQ-005 ``IndexedBook``: copia de Catálogo (de momento sale de ``common/data/books.json``).
"""
