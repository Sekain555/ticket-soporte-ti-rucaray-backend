import jwt
import datetime
from dotenv import load_dotenv
from fastapi import Request, HTTPException, status, Depends
import os

from repositories import tokens_api
from repositories import usuarios as usuarios_repo

load_dotenv()

# Clave secreta para codificar los tokens
SECRET_KEY = os.getenv("SECRET_KEY")
ALGORITHM = "HS256"
# Encabezado con el que se identifican los clientes de solo lectura (servidor MCP)
HEADER_TOKEN_API = "X-API-Key"


def crear_token(usuario: dict):
    payload = {
        "sub": str(usuario["id_usuario"]),  # id del usuario
        "usuario": usuario["usuario"],
        "rol": usuario["rol"],
        "exp": datetime.datetime.now(datetime.timezone.utc)
        + datetime.timedelta(hours=8),  # expira en 8 horas
    }
    token = jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)
    return token


def verificar_token(token: str):
    try:
        payload = jwt.decode(
            token, SECRET_KEY, algorithms=[ALGORITHM], options={"verify_exp": True}
        )
        return payload
    except Exception as e:
        print("Error al verificar token:", repr(e))
        return None


def _extraer_token_de_header(request: Request) -> str:
    auth_header = request.headers.get("Authorization")
    if not auth_header:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token faltante",
        )

    parts = auth_header.strip().split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Formato Authorization inválido (usa 'Bearer <token>')",
        )
    return parts[1]


def _payload_de_token_api(request: Request, token_api: str) -> dict:
    dueno = tokens_api.validar(token_api)
    if not dueno:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token de acceso inválido, vencido o anulado",
        )
    # Lo usa el middleware para avisar del vencimiento en la respuesta
    request.state.token_dias_restantes = int(dueno["dias_restantes"])
    return {
        "sub": str(dueno["id_usuario"]),
        "usuario": dueno["usuario"],
        "rol": dueno["rol"],
    }


def obtener_payload(request: Request) -> dict:
    token_api = request.headers.get(HEADER_TOKEN_API)
    if token_api:
        return _payload_de_token_api(request, token_api)

    token = _extraer_token_de_header(request)
    payload = verificar_token(token)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token inválido o expirado",
        )

    # El token vive hasta 8 h: se valida contra BD para que inhabilitar un
    # usuario o cambiarle el rol tenga efecto inmediato en todos los endpoints.
    try:
        id_usuario = int(payload.get("sub"))
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Subject (sub) inválido",
        )
    acceso = usuarios_repo.obtener_acceso_actual(id_usuario)
    if not acceso or not acceso["activo"]:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuario inhabilitado o inexistente",
        )
    payload["rol"] = acceso["rol"]
    return payload


def obtener_usuario_desde_request(request: Request) -> dict:
    payload = obtener_payload(request)

    sub = payload.get("sub")
    rol = payload.get("rol")
    usuario = payload.get("usuario")

    if sub is None or rol is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token sin 'sub' o 'rol'",
        )

    try:
        id_usuario = int(sub)
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Subject (sub) inválido",
        )

    return {
        "id_usuario": id_usuario,
        "rol": rol,
        "usuario": usuario,
        "payload": payload,
    }


def role_required(roles_permitidos: list[str]):
    def wrapper(usuario=Depends(obtener_usuario_desde_request)):
        rol_usuario = usuario["rol"]
        if rol_usuario not in roles_permitidos:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Acción no permitida para el rol '{rol_usuario}'",
            )
        return usuario

    return wrapper
