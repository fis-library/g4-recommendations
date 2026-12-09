# g4-recommendations · Microservicio de Recomendaciones

API dummy del micro de Recomendaciones de G4: lotes de recomendaciones personalizadas, respuesta
(wishlist / descartar / no me interesa), preferencias, libros parecidos y tendencias. Según
«Requisitos Recomendaciones + Reseñas (v1)».

Stack: Django 5.2 + Django REST Framework + MongoDB (`django-mongodb-backend`).
Puerto local **8011**, base de datos `recommendations_db`.

> **Estado: esqueleto.** Todas las rutas del documento están registradas y aplican ya la
> autenticación y los permisos, pero responden `501 NOT_IMPLEMENTED`. Solo `/health`, `/ready`
> y `/docs` funcionan del todo. Los requisitos se van implementando endpoint a endpoint.

## Arranque

Hace falta Python 3.12 o más reciente y Docker.

```bash
docker compose up -d mongo              # MongoDB 7 en localhost:27017 (compartido con g4-reviews)
python -m venv .venv
.venv\Scripts\activate                  # Windows  (Linux/macOS: source .venv/bin/activate)
pip install -r requirements.txt
cp .env.example .env                    # opcional, los valores por defecto ya sirven
python manage.py migrate
python manage.py runserver 8011
python manage.py test                   # necesita Mongo arrancado
```

- Swagger: http://localhost:8011/api/v1/docs
- Admin de Django: http://localhost:8011/admin/ (`python manage.py createsuperuser`)

## Convenciones dummy

| Cabecera | Para qué | Ejemplo |
|---|---|---|
| `Authorization` | Usuario (sin token, las rutas de usuario dan 401) | `Bearer dummy-u_123` |
| `X-Plan` | Plan: `BASIC` (por defecto), `MEDIUM`, `ADVANCED` | `X-Plan: MEDIUM` |
| `X-Role` | Rutas de moderación (sin ella, 403) | `X-Role: admin` |

- Base `/api/v1`, sin barra final, JSON en camelCase, fechas ISO 8601 UTC.
- Paginación `?limit=20&offset=0` → `{count, next, previous, results}`.
- Errores: `{"code": "...", "message": "..."}` (+ `fields`, `limit`, `feature`... según el caso).
- Usuarios de prueba (`common/data/users.json`): `u_123` lector_34, `u_201` lectora_macondo,
  `u_202` javi_relee, `u_203` ana_novelas.
- Catálogo mock (`common/data/books.json`): `bk_0001` a `bk_0010`. `bk_0009` simula la caída de Biblioteca
  (503 al añadirlo a la wishlist).
- Límites de cada plan: `PLAN_LIMITS` en `config/settings.py`.
- Los eventos de Pub/Sub se simulan escribiéndolos en el log (`common/events.py`); los entrantes
  se simulan con `POST /api/v1/dev/events`.

```bash
curl localhost:8011/api/v1/health
curl -H "Authorization: Bearer dummy-u_123" -H "X-Plan: MEDIUM" localhost:8011/api/v1/recommendation-usage/me
```

## Estructura

```
├─ config/            settings, urls (proyecto Django)
├─ common/            auth dummy, planes, errores, paginación, eventos, health, datos mock
│                     (igual que en g4-reviews: si cambias uno, cópialo al otro)
├─ mongo_migrations/  migraciones de admin/auth/contenttypes para MongoDB
└─ recommendations/
   ├─ views.py        un APIView por ruta; los métodos son stub(...) hasta implementarlos
   ├─ urls.py         rutas del documento
   ├─ models.py, serializers.py, services.py, engine.py   (docstring con lo que irá en cada uno)
   ├─ management/commands/seed.py              python manage.py seed (pendiente)
   └─ tests/
```

### Implementar un endpoint

1. Modelo en `models.py` y `python manage.py makemigrations`.
2. Serializer y lógica en `serializers.py` / `services.py`. Los errores se lanzan con
   `ApiError(status, "CODE", "mensaje", **extra)`, `require_feature(...)` o
   `usage_limit_exceeded(...)` (`common/exceptions.py` y `common/plans.py`).
3. En `views.py`, cambiar `get = stub(...)` por un método `def get(self, request): ...` y
   anotarlo con `@extend_schema` para Swagger.
4. Test en `tests/` y quitar la ruta de `ROUTES` en `tests/test_routes.py`.
