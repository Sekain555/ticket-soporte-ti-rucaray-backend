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
DIAS_AVISO = 5
# Días (hacia arriba) que le quedan a un token (alias t de tokens_api)
SQL_DIAS_RESTANTES = "CEIL(TIMESTAMPDIFF(SECOND, NOW(), t.fecha_expiracion) / 86400)"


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
        SELECT t.id_token, t.alcance, u.id_usuario, u.usuario, u.rol,
               """ + SQL_DIAS_RESTANTES + """ AS dias_restantes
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


def registrar_uso(token: str, ruta: str, id_ticket, codigo: int) -> None:
    """Anota una consulta hecha con token. Los tokens desconocidos no se anotan."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
        INSERT INTO tokens_api_usos (id_token, ruta, id_ticket, codigo, fecha)
        SELECT id_token, %s, %s, %s, NOW() FROM tokens_api WHERE token_hash = %s
        """,
        (ruta[:255], id_ticket, codigo, _hash(token)),
    )
    conn.commit()
    cursor.close()
    conn.close()


def listar() -> list:
    """Todos los tokens con su dueño y estado. Nunca devuelve el hash."""
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute(
        """
        SELECT t.id_token, t.alcance, t.origen, t.fecha_creacion, t.fecha_expiracion,
               t.ultimo_uso, u.nombre, u.apellido, u.usuario,
               CASE
                   WHEN t.activo = 0 OR u.activo = 0 THEN 'anulado'
                   WHEN t.fecha_expiracion <= NOW() THEN 'vencido'
                   ELSE 'activo'
               END AS estado,
               """ + SQL_DIAS_RESTANTES + """ AS dias_restantes
        FROM tokens_api t
        JOIN usuarios u ON u.id_usuario = t.id_usuario
        ORDER BY t.id_token DESC
        """
    )
    tokens = cursor.fetchall()
    cursor.close()
    conn.close()
    for token in tokens:
        token["dias_restantes"] = int(token["dias_restantes"])
        token["por_vencer"] = (
            token["estado"] == "activo" and token["dias_restantes"] <= DIAS_AVISO
        )
    return tokens


def listar_usos(id_token: int, limit: int = 50, offset: int = 0) -> list:
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute(
        """
        SELECT id_uso, ruta, id_ticket, codigo, fecha
        FROM tokens_api_usos
        WHERE id_token = %s
        ORDER BY id_uso DESC
        LIMIT %s OFFSET %s
        """,
        (id_token, limit, offset),
    )
    usos = cursor.fetchall()
    cursor.close()
    conn.close()
    return usos


def revocar_por_id(id_token: int) -> bool:
    """Anula un token activo. False si no existe o ya estaba anulado."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE tokens_api SET activo = 0 WHERE id_token = %s AND activo = 1",
        (id_token,),
    )
    anulado = cursor.rowcount > 0
    conn.commit()
    cursor.close()
    conn.close()
    return anulado
