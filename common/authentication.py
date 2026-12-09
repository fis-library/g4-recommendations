"""
Autenticación dummy (sustituye a la validación del JWT de Autenticación).

Cabecera: ``Authorization: Bearer dummy-<userId>``, por ejemplo ``Bearer dummy-u_123``.
El alias se busca en ``common/data/users.json``; si el usuario no está, el alias es el userId.
Más adelante: validar el JWT con la clave pública de Autenticación.
"""

from dataclasses import dataclass

from rest_framework import authentication, exceptions

from common.mock_data import get_user

TOKEN_PREFIX = "dummy-"


@dataclass(frozen=True)
class DummyUser:
    """Usuario ligero sacado del token; no se guarda en la base de datos."""

    id: str
    alias: str

    is_authenticated = True
    is_anonymous = False

    @property
    def pk(self):
        return self.id

    def __str__(self):
        return f"{self.id} ({self.alias})"


class DummyTokenAuthentication(authentication.BaseAuthentication):
    keyword = "Bearer"

    def authenticate(self, request):
        header = authentication.get_authorization_header(request).decode("utf-8", "ignore")
        if not header:
            return None

        parts = header.split()
        if len(parts) != 2 or parts[0] != self.keyword:
            raise exceptions.AuthenticationFailed("Cabecera Authorization no válida.")

        token = parts[1]
        if not token.startswith(TOKEN_PREFIX) or len(token) == len(TOKEN_PREFIX):
            raise exceptions.AuthenticationFailed("Token no válido. Formato: Bearer dummy-<userId>.")

        user_id = token[len(TOKEN_PREFIX):]
        known = get_user(user_id)
        alias = known["alias"] if known else user_id
        return DummyUser(id=user_id, alias=alias), token

    def authenticate_header(self, request):
        # Hace que DRF responda 401 (y no 403) cuando falta el token.
        return self.keyword
