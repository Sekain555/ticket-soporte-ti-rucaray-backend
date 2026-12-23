from database import get_connection


def listar_tipos_dispositivo(solo_activos: bool = False):
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    sql = "SELECT id_tipo_dispositivo, nombre, activo FROM tipos_dispositivo"
    if solo_activos:
        sql += " WHERE activo = 1"
    sql += " ORDER BY nombre ASC"
    cursor.execute(sql)
    tipos = cursor.fetchall()
    cursor.close()
    conn.close()
    return tipos


def existe_tipo_activo(nombre: str) -> bool:
    """Indica si el nombre corresponde a un tipo de dispositivo activo."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT 1 FROM tipos_dispositivo WHERE nombre = %s AND activo = 1",
        (nombre,),
    )
    existe = cursor.fetchone() is not None
    cursor.close()
    conn.close()
    return existe


def crear_tipo_dispositivo(nombre: str) -> int:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO tipos_dispositivo (nombre, activo) VALUES (%s, 1)",
        (nombre,),
    )
    conn.commit()
    id_tipo = cursor.lastrowid
    cursor.close()
    conn.close()
    return id_tipo


def editar_tipo_dispositivo(id_tipo: int, campos: dict):
    """
    Edita nombre y/o estado. Si cambia el nombre, actualiza también
    dispositivos.tipo_equipo para mantener la coherencia del inventario.
    """
    permitidos = {"nombre", "activo"}
    campos_validos = {k: v for k, v in campos.items() if k in permitidos and v is not None}
    if not campos_validos:
        raise ValueError("No se enviaron campos válidos para editar")

    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute(
            "SELECT nombre FROM tipos_dispositivo WHERE id_tipo_dispositivo = %s",
            (id_tipo,),
        )
        actual = cursor.fetchone()
        if not actual:
            raise ValueError("Tipo de dispositivo no encontrado")

        set_clause = ", ".join(f"{campo} = %s" for campo in campos_validos)
        valores = list(campos_validos.values()) + [id_tipo]
        cursor.execute(
            f"UPDATE tipos_dispositivo SET {set_clause} WHERE id_tipo_dispositivo = %s",
            valores,
        )
        nuevo = campos_validos.get("nombre")
        if nuevo and nuevo != actual["nombre"]:
            cursor.execute(
                "UPDATE dispositivos SET tipo_equipo = %s WHERE tipo_equipo = %s",
                (nuevo, actual["nombre"]),
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()
