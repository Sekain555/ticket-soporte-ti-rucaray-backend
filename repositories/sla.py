from database import get_connection

def listar_tipos_sla(solo_activos: bool = False):
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    sql = "SELECT id_sla, tipo_problema, tiempo_minimo_horas, tiempo_maximo_horas, activo FROM sla_tipos_problema"
    if solo_activos:
        sql += " WHERE activo = 1"
    sql += " ORDER BY tipo_problema ASC"
    cursor.execute(sql)
    tipos = cursor.fetchall()
    cursor.close()
    conn.close()
    return tipos


def crear_tipo_sla(tipo_problema, tiempo_minimo_horas, tiempo_maximo_horas):
    conn = get_connection()
    cursor = conn.cursor()
    sql = """
        INSERT INTO sla_tipos_problema (tipo_problema, tiempo_minimo_horas, tiempo_maximo_horas, activo)
        VALUES (%s, %s, %s, 1)
    """
    cursor.execute(sql, (tipo_problema, tiempo_minimo_horas, tiempo_maximo_horas))
    conn.commit()
    id_sla = cursor.lastrowid
    cursor.close()
    conn.close()
    return id_sla


def editar_tipo_sla(id_sla, campos: dict):
    permitidos = {"tipo_problema", "tiempo_minimo_horas", "tiempo_maximo_horas", "activo"}
    campos_validos = {k: v for k, v in campos.items() if k in permitidos and v is not None}
    if not campos_validos:
        raise ValueError("No se enviaron campos válidos para editar")

    conn = get_connection()
    cursor = conn.cursor()
    set_clause = ", ".join(f"{campo} = %s" for campo in campos_validos)
    valores = list(campos_validos.values()) + [id_sla]
    sql = f"UPDATE sla_tipos_problema SET {set_clause} WHERE id_sla = %s"
    cursor.execute(sql, valores)
    if cursor.rowcount == 0:
        cursor.close()
        conn.close()
        raise ValueError("Tipo de SLA no encontrado")
    conn.commit()
    cursor.close()
    conn.close()