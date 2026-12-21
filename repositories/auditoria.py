from database import get_connection

def registrar_accion(id_usuario_admin, accion, entidad_tipo, entidad_id=None, detalle=None):
    conn = get_connection()
    cursor = conn.cursor()
    sql = """
        INSERT INTO auditoria_admin (id_usuario_admin, accion, entidad_tipo, entidad_id, detalle, fecha)
        VALUES (%s, %s, %s, %s, %s, NOW())
    """
    cursor.execute(sql, (id_usuario_admin, accion, entidad_tipo, entidad_id, detalle))
    conn.commit()
    id_auditoria = cursor.lastrowid
    cursor.close()
    conn.close()
    return id_auditoria


def listar_auditoria(limit: int = 50, offset: int = 0):
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    sql = """
        SELECT a.id_auditoria, a.accion, a.entidad_tipo, a.entidad_id, a.detalle, a.fecha,
               admin.id_usuario AS id_admin, admin.nombre AS nombre_admin, admin.apellido AS apellido_admin
        FROM auditoria_admin a
        JOIN usuarios admin ON admin.id_usuario = a.id_usuario_admin
        ORDER BY a.fecha DESC
        LIMIT %s OFFSET %s
    """
    cursor.execute(sql, (limit, offset))
    registros = cursor.fetchall()
    cursor.close()
    conn.close()
    return registros