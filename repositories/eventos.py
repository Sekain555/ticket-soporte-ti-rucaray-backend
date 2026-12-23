import logging
from datetime import datetime, timedelta
from typing import Optional

from database import get_connection

logger = logging.getLogger(__name__)

# Catálogo de acciones que quedan en el historial del usuario.
# accion -> (entidad_tipo, etiqueta legible)
ACCIONES = {
    "ticket_creado": ("ticket", "Creó un ticket"),
    "ticket_comentario": ("ticket", "Comentó un ticket"),
    "ticket_cambio_estado": ("ticket", "Cambió el estado de un ticket"),
    "ticket_editado": ("ticket", "Editó un ticket"),
    "ticket_cambio_categoria": ("ticket", "Cambió el tipo de problema de un ticket"),
    "ticket_asignado": ("ticket", "Asignó un ticket"),
    "dispositivo_creado": ("dispositivo", "Creó un dispositivo"),
    "dispositivo_editado": ("dispositivo", "Editó un dispositivo"),
    "mantencion_creada": ("mantencion", "Creó una mantención"),
    "mantencion_comentario": ("mantencion", "Comentó una mantención"),
    "mantencion_cambio_estado": ("mantencion", "Cambió el estado de una mantención"),
    "mantencion_reprogramada": ("mantencion", "Reprogramó una mantención"),
}

# Tipos del feed de mantenciones -> acción del historial
ACCION_POR_TIPO_FEED_MANTENCION = {
    "creacion": "mantencion_creada",
    "comentario": "mantencion_comentario",
    "cambio_estado": "mantencion_cambio_estado",
    "reprogramacion": "mantencion_reprogramada",
}

ENTIDADES = {"ticket", "dispositivo", "mantencion"}

MAX_DETALLE = 500


def listar_acciones():
    """Catálogo de acciones para los filtros y etiquetas del frontend."""
    return [
        {"accion": accion, "entidad_tipo": entidad, "etiqueta": etiqueta}
        for accion, (entidad, etiqueta) in ACCIONES.items()
    ]


def registrar_evento(
    id_usuario: Optional[int],
    accion: str,
    entidad_id: Optional[int] = None,
    detalle: Optional[str] = None,
):
    """Anota una acción en el historial.

    Es de mejor esfuerzo: si falla, se deja constancia en el log y la acción
    original del usuario no se ve afectada.
    """
    if accion not in ACCIONES or not id_usuario:
        return None

    entidad_tipo = ACCIONES[accion][0]
    if detalle and len(detalle) > MAX_DETALLE:
        detalle = detalle[: MAX_DETALLE - 1] + "…"

    conn = None
    try:
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO auditoria_eventos (id_usuario, accion, entidad_tipo, entidad_id, detalle, fecha)
            VALUES (%s, %s, %s, %s, %s, NOW())
            """,
            (id_usuario, accion, entidad_tipo, entidad_id, detalle),
        )
        conn.commit()
        id_evento = cursor.lastrowid
        cursor.close()
        return id_evento
    except Exception:
        logger.exception("No se pudo registrar el evento %s", accion)
        return None
    finally:
        if conn is not None:
            conn.close()


def listar_eventos_usuario(
    id_usuario: int,
    accion: Optional[str] = None,
    entidad_tipo: Optional[str] = None,
    desde: Optional[str] = None,
    hasta: Optional[str] = None,
    limit: int = 20,
    offset: int = 0,
):
    """Historial de un usuario, del más reciente al más antiguo.

    `desde` y `hasta` son fechas (YYYY-MM-DD) y ambas se incluyen completas.
    """
    where = ["id_usuario = %s"]
    params = [id_usuario]

    if accion:
        where.append("accion = %s")
        params.append(accion)
    if entidad_tipo:
        where.append("entidad_tipo = %s")
        params.append(entidad_tipo)
    if desde:
        where.append("fecha >= %s")
        params.append(datetime.strptime(desde, "%Y-%m-%d"))
    if hasta:
        where.append("fecha < %s")
        params.append(datetime.strptime(hasta, "%Y-%m-%d") + timedelta(days=1))

    where_sql = " AND ".join(where)

    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute(
        f"SELECT COUNT(*) AS total FROM auditoria_eventos WHERE {where_sql}",
        tuple(params),
    )
    total = cursor.fetchone()["total"]

    cursor.execute(
        f"""
        SELECT id_evento, accion, entidad_tipo, entidad_id, detalle, fecha
        FROM auditoria_eventos
        WHERE {where_sql}
        ORDER BY fecha DESC, id_evento DESC
        LIMIT %s OFFSET %s
        """,
        tuple(params) + (limit, offset),
    )
    eventos = cursor.fetchall()
    cursor.close()
    conn.close()

    for e in eventos:
        e["etiqueta"] = ACCIONES.get(e["accion"], (None, e["accion"]))[1]
        if e.get("fecha") is not None and not isinstance(e["fecha"], str):
            e["fecha"] = str(e["fecha"])

    return {"eventos": eventos, "total": total, "limit": limit, "offset": offset}
