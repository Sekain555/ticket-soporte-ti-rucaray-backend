from database import get_connection
from repositories.usuarios import ROLES_VEN_TODO
from typing import Optional
from datetime import timedelta
from repositories import mantencion_feed
from repositories import notificaciones as notif_repo
from templates.email_templates import template_mantencion
from services.email import enviar_email, enviar_email_multiples


def serializar_mantencion(m: dict) -> dict:
    """Convierte campos no serializables (timedelta, date) a string."""
    if not m:
        return m
    for campo in ('hora_inicio', 'hora_fin'):
        if isinstance(m.get(campo), timedelta):
            total = int(m[campo].total_seconds())
            horas = total // 3600
            minutos = (total % 3600) // 60
            m[campo] = f"{horas:02d}:{minutos:02d}"
    for campo in ('fecha_propuesta', 'fecha_creacion', 'fecha_actualizacion'):
        if m.get(campo) is not None and not isinstance(m[campo], str):
            m[campo] = str(m[campo])
    return m


# Crear una nueva mantención
def crear_mantencion(
    id_usuario_solicitante: int,
    titulo: str,
    descripcion: Optional[str],
    fecha_propuesta: str,
    hora_inicio: str,
    hora_fin: str,
):
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)

    # Validar conflicto de horario
    cursor.execute(
        """
        SELECT id_mantencion, titulo, hora_inicio, hora_fin
        FROM mantenciones
        WHERE fecha_propuesta = %s
          AND estado != 'cancelado'
          AND %s < hora_fin
          AND %s > hora_inicio
        LIMIT 1
        """,
        (fecha_propuesta, hora_inicio, hora_fin),
    )
    conflicto = cursor.fetchone()
    if conflicto:
        conflicto = serializar_mantencion(conflicto)
        cursor.close()
        conn.close()
        raise ValueError(
            f"Conflicto de horario con la mantención #{conflicto['id_mantencion']} "
            f"'{conflicto['titulo']}' "
            f"({conflicto['hora_inicio']} - {conflicto['hora_fin']})"
        )

    cursor.execute(
        """
        INSERT INTO mantenciones (
            titulo, descripcion, id_usuario_solicitante,
            fecha_propuesta, hora_inicio, hora_fin,
            estado, fecha_creacion, fecha_actualizacion
        )
        VALUES (%s, %s, %s, %s, %s, %s, 'propuesto', NOW(), NOW())
        """,
        (titulo, descripcion, id_usuario_solicitante,
         fecha_propuesta, hora_inicio, hora_fin),
    )
    conn.commit()
    id_mantencion = cursor.lastrowid

    # Obtener tecnicos para notificar
    cursor.execute("SELECT id_usuario, correo FROM usuarios WHERE rol IN ('admin', 'soporte')")
    rows = cursor.fetchall()
    tecnicos = [r['id_usuario'] for r in rows]
    correos_tecnicos = [r['correo'] for r in rows]

    cursor.close()
    conn.close()

    # Registrar en feed
    mantencion_feed.agregar_evento(
        id_mantencion, id_usuario_solicitante, 'creacion', 'Mantención creada'
    )

    notif_repo.notificar_usuarios(
        tecnicos, 'mantencion_creada',
        f"Nueva mantención agendada: {titulo}",
        referencia_id=id_mantencion, referencia_tipo='mantencion'
    )

    enviar_email_multiples(
        correos_tecnicos,
        f"Nueva mantención agendada: {titulo}",
        template_mantencion(id_mantencion, titulo, 'propuesto', fecha_propuesta, hora_inicio, hora_fin)
    )

    return id_mantencion


# Listar mantenciones — admin/soporte/directivo ven todas, usuario solo las propias
def listar_mantenciones(
    rol: str,
    id_usuario: int,
    estado: Optional[str] = None,
    limit: int = 10,
    offset: int = 0,
):
    conn = None
    cursor = None
    result = []
    total = 0

    ESTADOS_VALIDOS = {'propuesto', 'confirmado', 'reprogramado', 'cancelado'}

    try:
        conn = get_connection()
        cursor = conn.cursor(dictionary=True)

        where_clauses = []
        params = []

        if rol not in ROLES_VEN_TODO:
            where_clauses.append('m.id_usuario_solicitante = %s')
            params.append(id_usuario)

        if estado and estado.strip().lower() in ESTADOS_VALIDOS:
            where_clauses.append('m.estado = %s')
            params.append(estado.strip().lower())

        where_sql = ('WHERE ' + ' AND '.join(where_clauses)) if where_clauses else ''

        base_sql = f"""
            SELECT
                m.*,
                us.nombre AS nombre_solicitante,
                us.apellido AS apellido_solicitante,
                ua.nombre AS nombre_asignado,
                ua.apellido AS apellido_asignado
            FROM mantenciones m
            JOIN usuarios us ON m.id_usuario_solicitante = us.id_usuario
            LEFT JOIN usuarios ua ON m.id_usuario_asignado = ua.id_usuario
            {where_sql}
        """

        count_sql = f"SELECT COUNT(*) AS total FROM mantenciones m {where_sql}"
        cursor.execute(count_sql, tuple(params) if params else None)
        row = cursor.fetchone()
        total = row['total'] if row else 0

        cursor.execute(
            base_sql + ' ORDER BY m.fecha_propuesta ASC, m.hora_inicio ASC LIMIT %s OFFSET %s',
            tuple(params) + (limit, offset),
        )
        result = [serializar_mantencion(m) for m in cursor.fetchall()]

    except Exception as e:
        print('❌ Error listando mantenciones:', e)
        result = []

    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

    return {'mantenciones': result, 'total': total, 'limit': limit, 'offset': offset}


# Obtener mantención por ID
def obtener_mantencion(id_mantencion: int):
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute(
        """
        SELECT
            m.*,
            us.nombre AS nombre_solicitante,
            us.apellido AS apellido_solicitante,
            us.departamento AS departamento_solicitante,
            us.puesto AS puesto_solicitante,
            ua.nombre AS nombre_asignado,
            ua.apellido AS apellido_asignado
        FROM mantenciones m
        JOIN usuarios us ON m.id_usuario_solicitante = us.id_usuario
        LEFT JOIN usuarios ua ON m.id_usuario_asignado = ua.id_usuario
        WHERE m.id_mantencion = %s
        """,
        (id_mantencion,),
    )
    mantencion = serializar_mantencion(cursor.fetchone())
    cursor.close()
    conn.close()
    return mantencion


# Actualizar estado de una mantención (solo admin/soporte)
def actualizar_estado_mantencion(
    id_mantencion: int,
    nuevo_estado: str,
    id_usuario: int,
    rol: str,
    notas_soporte: Optional[str] = None,
):
    if rol not in ('admin', 'soporte'):
        raise PermissionError('No autorizado')

    ESTADOS_VALIDOS = {'propuesto', 'confirmado', 'reprogramado', 'cancelado'}
    if nuevo_estado not in ESTADOS_VALIDOS:
        raise ValueError(f'Estado inválido: {nuevo_estado}')

    conn = get_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute(
        """
        SELECT m.estado, m.id_usuario_solicitante, m.titulo,
               u.correo AS correo_solicitante
        FROM mantenciones m
        JOIN usuarios u ON m.id_usuario_solicitante = u.id_usuario
        WHERE m.id_mantencion = %s
        """,
        (id_mantencion,)
    )
    row = cursor.fetchone()
    if not row:
        cursor.close()
        conn.close()
        raise ValueError(f'Mantención {id_mantencion} no encontrada')

    estado_anterior = row['estado']

    cursor.execute(
        """
        UPDATE mantenciones
        SET estado = %s,
            notas_soporte = COALESCE(%s, notas_soporte),
            fecha_actualizacion = NOW()
        WHERE id_mantencion = %s
        """,
        (nuevo_estado, notas_soporte, id_mantencion),
    )

    id_solicitante = row['id_usuario_solicitante']

    conn.commit()

    if id_solicitante != id_usuario:
        notif_repo.crear_notificacion(
            id_solicitante, 'mantencion_actualizada',
            f"Tu mantención #{id_mantencion} cambió a: {nuevo_estado}",
            referencia_id=id_mantencion, referencia_tipo='mantencion'
        )

    if id_solicitante != id_usuario:
        enviar_email(
            row['correo_solicitante'],
            f"Tu mantención #{id_mantencion} ha sido actualizada",
            template_mantencion(id_mantencion, row['titulo'], nuevo_estado, '', '', '')
        )

    cursor.close()
    conn.close()

    # Registrar en feed
    detalle = f"Estado actualizado: {estado_anterior} → {nuevo_estado}"
    if notas_soporte and notas_soporte.strip():
        detalle += f" | {notas_soporte.strip()}"
    mantencion_feed.agregar_evento(id_mantencion, id_usuario, 'cambio_estado', detalle)

    return True

# Reprogramar una mantención (solo admin/soporte)
def reprogramar_mantencion(
    id_mantencion: int,
    nueva_fecha: str,
    nueva_hora_inicio: str,
    nueva_hora_fin: str,
    id_usuario: int,
    rol: str,
    notas: Optional[str] = None,
):
    if rol not in ('admin', 'soporte'):
        raise PermissionError('No autorizado')

    conn = get_connection()
    cursor = conn.cursor(dictionary=True)

    # Obtener datos actuales
    cursor.execute(
        """
        SELECT m.fecha_propuesta, m.hora_inicio, m.hora_fin, m.id_usuario_solicitante, m.titulo,
               u.correo AS correo_solicitante
        FROM mantenciones m
        JOIN usuarios u ON m.id_usuario_solicitante = u.id_usuario
        WHERE m.id_mantencion = %s
        """,
        (id_mantencion,)
    )
    row = cursor.fetchone()
    if not row:
        cursor.close()
        conn.close()
        raise ValueError(f'Mantención {id_mantencion} no encontrada')

    fila_actual = serializar_mantencion(row)
    fecha_anterior = fila_actual['fecha_propuesta']
    hora_inicio_anterior = fila_actual['hora_inicio']
    hora_fin_anterior = fila_actual['hora_fin']
    id_solicitante = row['id_usuario_solicitante']

    # Validar conflicto excluyendo la mantención actual
    cursor.execute(
        """
        SELECT id_mantencion, titulo, hora_inicio, hora_fin
        FROM mantenciones
        WHERE fecha_propuesta = %s
          AND estado != 'cancelado'
          AND id_mantencion != %s
          AND %s < hora_fin
          AND %s > hora_inicio
        LIMIT 1
        """,
        (nueva_fecha, id_mantencion, nueva_hora_inicio, nueva_hora_fin),
    )
    conflicto = cursor.fetchone()
    if conflicto:
        conflicto = serializar_mantencion(conflicto)
        cursor.close()
        conn.close()
        raise ValueError(
            f"Conflicto de horario con la mantención #{conflicto['id_mantencion']} "
            f"'{conflicto['titulo']}' "
            f"({conflicto['hora_inicio']} - {conflicto['hora_fin']})"
        )

    cursor.execute(
        """
        UPDATE mantenciones
        SET fecha_propuesta = %s,
            hora_inicio = %s,
            hora_fin = %s,
            estado = 'reprogramado',
            notas_soporte = COALESCE(%s, notas_soporte),
            fecha_actualizacion = NOW()
        WHERE id_mantencion = %s
        """,
        (nueva_fecha, nueva_hora_inicio, nueva_hora_fin, notas, id_mantencion),
    )
    conn.commit()

    if id_solicitante != id_usuario:
        notif_repo.crear_notificacion(
            id_solicitante, 'mantencion_reprogramada',
            f"Tu mantención #{id_mantencion} ha sido reprogramada",
            referencia_id=id_mantencion, referencia_tipo='mantencion'
        )

    if id_solicitante != id_usuario:
        enviar_email(
            row['correo_solicitante'],
            f"Tu mantención #{id_mantencion} ha sido reprogramada",
            template_mantencion(id_mantencion, row['titulo'], 'reprogramado', nueva_fecha, nueva_hora_inicio, nueva_hora_fin)
        )

    cursor.close()
    conn.close()

    # Registrar en feed
    detalle = (
        f"Reprogramado: {fecha_anterior} {hora_inicio_anterior}-{hora_fin_anterior} "
        f"→ {nueva_fecha} {nueva_hora_inicio}-{nueva_hora_fin}"
    )
    if notas and notas.strip():
        detalle += f" | {notas.strip()}"
    mantencion_feed.agregar_evento(id_mantencion, id_usuario, 'reprogramacion', detalle)

    return True