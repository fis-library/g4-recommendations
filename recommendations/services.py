"""
Lógica de negocio del micro de Recomendaciones. Pendiente de implementar.

- Pedir lote: límite mensual (PREQ-001), tamaño según plan (PREQ-002), un solo lote en curso.
- Completar el lote pasados ``settings.BATCH_DELAY_SECONDS`` (mock del cálculo en segundo
  plano) y publicar ``recommendation.batch.ready``.
- Responder a una recomendación; ACCEPTED hace el POST (mock) a la wishlist de Biblioteca.
- Preferencias (PREQ-004) y borrado del perfil de gustos al desactivar la personalización.
- Handlers de eventos entrantes (FREQ-011, FREQ-013) y recálculo programado (FREQ-010).
"""
