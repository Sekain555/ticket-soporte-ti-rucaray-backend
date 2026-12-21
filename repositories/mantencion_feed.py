from database import get_connection
from typing import Optional
from repositories import notificaciones as notif_repo
from services.email import enviar_email_multiples
from templates.email_templates import template_comentario
from repositories import menciones as menciones_repo
from repositories import eventos
import re


def agregar_evento(id_mantencion: int, id_usuario: int, tipo: str, detalle: str):
    """Registra un evento en el feed de la mantención."""
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute(
        """
        INSERT INTO mantencion_feed (id_mantencion, id_usuario, tipo, detalle, fecha)
        VALUES (%s, %s, %s, %s, NOW())
        """,
        (id_mantencion, id_usuario, tipo, detalle),
    )

    # Obtener destinatarios de la mantención
    cursor.execute(
        """
        SELECT m.id_usuario_solicitante, m.id_usuario_asignado, m.titulo,
               u.correo AS correo_solicitante
        FROM mantenciones m
        JOIN usuarios u ON m.id_usuario_solicitante = u.id_usuario
        WHERE m.id_mantencion = %s
        """,
        (id_mantencion,)
    )
    mantencion = cursor.fetchone()

    correo_asignado = None
    if mantencion and mantencion.get('id_usuario_asignado'):
        cursor.execute(
            "SELECT correo FROM usuarios WHERE id_usuario = %s",
            (mantencion['id_usuario_asignado'],)
        )
        asignado = cursor.fetchone()
        correo_asignado = asignado['correo'] if asignado else None

    correo_autor = None
    cursor.execute(
        "SELECT correo, nombre, apellido FROM usuarios WHERE id_usuario = %s",
        (id_usuario,)
    )
    autor = cursor.fetchone()
    correo_autor = autor['correo'] if autor else None
    nombre_autor = f"{autor['nombre']} {autor['apellido']}" if autor else str(id_usuario)

    # Detectar menciones en el comentario
    usuarios_mencionados = []
    correos_mencionados = []
    if tipo == 'comentario' and detalle:
        nombres = re.findall(r'@([A-Za-záéíóúÁÉÍÓÚñÑ]+)', detalle)
        if nombres:
            formato = ','.join(['%s'] * len(nombres))
            cursor.execute(
                f"SELECT id_usuario, correo, nombre, apellido FROM usuarios WHERE CONCAT(nombre, apellido) IN ({formato})",
                tuple(nombres)
            )
            mencionados = cursor.fetchall()
            usuarios_mencionados = [m['id_usuario'] for m in mencionados]
            correos_mencionados = [m['correo'] for m in mencionados if m['correo'] != correo_autor]

    conn.commit()
    id_feed = cursor.lastrowid

    if usuarios_mencionados:
        menciones_repo.registrar_menciones(usuarios_mencionados, id_mantencion, 'mantencion', id_feed)

    cursor.close()
    conn.close()

    accion = eventos.ACCION_POR_TIPO_FEED_MANTENCION.get(tipo)
    if accion:
        eventos.registrar_evento(id_usuario, accion, id_mantencion, detalle)

    # Notificar solo si es comentario
    if tipo == 'comentario' and mantencion:
        destinatarios_normales = list({mantencion['id_usuario_solicitante'], mantencion.get('id_usuario_asignado')} - {None, id_usuario})
        destinatarios_normales = list(set(destinatarios_normales) - set(usuarios_mencionados))

        if destinatarios_normales:
            notif_repo.notificar_usuarios(
                destinatarios_normales, 'comentario_mantencion',
                f"Nuevo comentario en mantención #{id_mantencion}",
                referencia_id=id_mantencion, referencia_tipo='mantencion'
            )

        if usuarios_mencionados:
            notif_repo.notificar_usuarios(
                [u for u in usuarios_mencionados if u != id_usuario],
                'mencion_mantencion',
                f"Te mencionaron en la mantención #{id_mantencion}",
                referencia_id=id_mantencion, referencia_tipo='mantencion'
            )

    if tipo == 'comentario' and mantencion:
        correos_normales = list(set([c for c in [mantencion['correo_solicitante'], correo_asignado] if c and c != correo_autor]) - set(correos_mencionados))
    
        if correos_normales:
            enviar_email_multiples(
                correos_normales,
                f"Nuevo comentario en mantención #{id_mantencion}",
                template_comentario(id_mantencion, mantencion['titulo'], detalle, nombre_autor)
            )
    
        if correos_mencionados:
            enviar_email_multiples(
                correos_mencionados,
                f"Te mencionaron en la mantención #{id_mantencion}",
                template_comentario(id_mantencion, mantencion['titulo'], detalle, nombre_autor)
            )

    return id_feed


def listar_feed(id_mantencion: int):
    """Retorna el feed completo de una mantención con datos del usuario."""
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute(
        """
        SELECT
            f.*,
            u.nombre AS nombre_usuario,
            u.apellido AS apellido_usuario
        FROM mantencion_feed f
        JOIN usuarios u ON f.id_usuario = u.id_usuario
        WHERE f.id_mantencion = %s
        ORDER BY f.fecha ASC
        """,
        (id_mantencion,),
    )
    feed = cursor.fetchall()
    # Serializar datetime a string
    for item in feed:
        if item.get('fecha') and not isinstance(item['fecha'], str):
            item['fecha'] = str(item['fecha'])
    cursor.close()
    conn.close()
    return feed