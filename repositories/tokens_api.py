"""Tokens de acceso de solo lectura para clientes externos (servidor MCP).

El token es aleatorio y solo se guarda su hash SHA-256: se muestra una única
vez, al emitirlo.
"""
import hashlib
import secrets

from database import get_connection

PREFIJO = "str_"
VIGENCIA_DIAS = 30
ALCANCE_LECTURA = "lectura"
ORIGEN_POR_DEFECTO = "Claude MCP"


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def emitir(id_usuario: int, origen: str = ORIGEN_POR_DEFECTO) -> dict:
    """Crea un token y anula los anteriores del mismo usuario."""
    token = PREFIJO + secrets.token_urlsafe(32)

    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute(
        "UPDATE tokens_api SET activo = 0 WHERE id_usuario = %s AND activo = 1",
        (id_usuario,),
    )
    cursor.execute(
        """
        INSERT INTO tokens_api
            (id_usuario, token_hash, alcance, origen, fecha_creacion, fecha_expiracion, activo)
        VALUES (%s, %s, %s, %s, NOW(), NOW() + INTERVAL %s DAY, 1)
        """,
        (id_usuario, _hash(token), ALCANCE_LECTURA, origen, VIGENCIA_DIAS),
    )
    id_token = cursor.lastrowid
    cursor.execute(
        "SELECT fecha_expiracion FROM tokens_api WHERE id_token = %s", (id_token,)
    )
    expira = cursor.fetchone()["fecha_expiracion"]
    conn.commit()
    cursor.close()
    conn.close()

    return {
        "id_token": id_token,
        "token": token,
        "alcance": ALCANCE_LECTURA,
        "fecha_expiracion": str(expira),
    }


def revocar(id_usuario: int) -> int:
    """Anula los tokens activos del usuario. Devuelve cuántos anuló."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE tokens_api SET activo = 0 WHERE id_usuario = %s AND activo = 1",
        (id_usuario,),
    )
    anulados = cursor.rowcount
    conn.commit()
    cursor.close()
    conn.close()
    return anulados


def validar(token: str):
    """Devuelve el dueño del token si está vigente, o None. Registra el uso."""
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute(
        """
        SELECT t.id_token, t.alcance, u.id_usuario, u.usuario, u.rol
        FROM tokens_api t
        JOIN usuarios u ON u.id_usuario = t.id_usuario
        WHERE t.token_hash = %s
          AND t.activo = 1
          AND t.fecha_expiracion > NOW()
          AND u.activo = 1
        """,
        (_hash(token),),
    )
    dueno = cursor.fetchone()
    if dueno:
        cursor.execute(
            "UPDATE tokens_api SET ultimo_uso = NOW() WHERE id_token = %s",
            (dueno["id_token"],),
        )
        conn.commit()
    cursor.close()
    conn.close()
    return dueno
