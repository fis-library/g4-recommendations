"""
Motor de recomendación (FREQ-011). Pendiente de implementar.

En la dummy: candidatos del catálogo mock menos los libros que el usuario ya tiene y los de
géneros excluidos, ordenados por afinidad fija + peso de los géneros que le gustan; sin datos
o con la personalización desactivada, tendencias (FREQ-009). El motor real (similitud del
coseno, Elasticsearch...) queda para después.
"""
