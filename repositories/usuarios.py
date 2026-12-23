from database import get_connection
import bcrypt

# Debe coincidir con el ENUM de usuarios.rol en la BD
ROLES_VALIDOS = {"admin", "soporte", "usuario_rucaray", "directivo"}

# Roles que ven todos los tickets y mantenciones (no implica poder gestionarlos)
ROLES_VEN_TODO = {"admin", "soporte", "directivo"}

# Crear usuario
def crear_usuario(nombre, apellido, correo, usuario, contraseña, rol, departamento, puesto):
    conn = get_connection()
    cursor = conn.cursor()
    salt = bcrypt.gensalt()
    hashed_pw = bcrypt.hashpw(contraseña.encode('utf-8'), salt)
    sql = """
        INSERT INTO usuarios (nombre, apellido, correo, usuario, contraseña, rol, fecha_creacion, departamento, puesto)
        VALUES (%s, %s, %s, %s, %s, %s, NOW(), %s, %s)
    """
    cursor.execute(sql, (nombre, apellido, correo, usuario, hashed_pw.decode('utf-8'), rol, departamento, puesto))
    conn.commit()
    id_usuario = cursor.lastrowid
    cursor.close()
    conn.close()
    return id_usuario

# Autenticación de usuario
def autenticar_usuario(usuario, contraseña):
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    sql = "SELECT * FROM usuarios WHERE usuario = %s"
    cursor.execute(sql, (usuario,))
    user = cursor.fetchone()
    cursor.close()
    conn.close()

    if not user or not bcrypt.checkpw(contraseña.encode("utf-8"), user["contraseña"].encode("utf-8")):
        return None
    if not user.get("activo", 1):
        raise PermissionError("Usuario inhabilitado")
    return user

# Listar usuarios
def listar_usuarios(rol: str = None, incluir_inactivos: bool = False):
    """
    Por defecto lista solo usuarios activos con los datos básicos.
    Con incluir_inactivos=True (vista admin) devuelve todos, con más datos y el estado.
    """
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)

    if incluir_inactivos:
        columnas = "id_usuario, nombre, apellido, correo, usuario, rol, departamento, puesto, activo"
    else:
        columnas = "id_usuario, nombre, apellido, rol, puesto"

    condiciones = []
    params = []
    if not incluir_inactivos:
        condiciones.append("activo = 1")
    if rol == "tecnicos":
        condiciones.append("rol IN ('admin', 'soporte')")
    elif rol:
        condiciones.append("rol = %s")
        params.append(rol)

    where_sql = ("WHERE " + " AND ".join(condiciones)) if condiciones else ""
    cursor.execute(
        f"SELECT {columnas} FROM usuarios {where_sql} ORDER BY nombre ASC",
        tuple(params),
    )
    users = cursor.fetchall()
    cursor.close()
    conn.close()
    return users


def obtener_acceso_actual(id_usuario: int):
    """Rol y estado vigentes en BD (el token puede estar desactualizado)."""
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute(
        "SELECT rol, activo FROM usuarios WHERE id_usuario = %s", (id_usuario,)
    )
    acceso = cursor.fetchone()
    cursor.close()
    conn.close()
    return acceso

def obtener_usuario_por_correo(correo: str):
    """
    Devuelve los datos del usuario a partir del correo, incluyendo id y contraseña hash.
    """
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    sql = "SELECT id_usuario, nombre, apellido, correo, usuario, contraseña, rol FROM usuarios WHERE correo = %s"
    cursor.execute(sql, (correo,))
    usuario = cursor.fetchone()
    cursor.close()
    conn.close()
    return usuario

def obtener_usuario_por_id(id_usuario: int):
    """
    Devuelve información básica del usuario a partir del id.
    """
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    sql = "SELECT id_usuario, nombre, apellido, correo, usuario, rol FROM usuarios WHERE id_usuario = %s"
    cursor.execute(sql, (id_usuario,))
    usuario = cursor.fetchone()
    cursor.close()
    conn.close()
    return usuario

# --- Editar usuario ---
def editar_usuario(id_usuario, campos: dict):
    """
    Actualiza solo los campos permitidos que vengan en el dict.
    campos puede incluir: nombre, apellido, correo, departamento, puesto, rol
    """
    permitidos = {"nombre", "apellido", "correo", "departamento", "puesto", "rol"}
    campos_validos = {k: v for k, v in campos.items() if k in permitidos and v is not None}

    if not campos_validos:
        raise ValueError("No se enviaron campos válidos para editar")

    conn = get_connection()
    cursor = conn.cursor()
    set_clause = ", ".join(f"{campo} = %s" for campo in campos_validos)
    valores = list(campos_validos.values()) + [id_usuario]
    sql = f"UPDATE usuarios SET {set_clause} WHERE id_usuario = %s"
    cursor.execute(sql, valores)
    if cursor.rowcount == 0:
        cursor.close()
        conn.close()
        raise ValueError("Usuario no encontrado")
    conn.commit()
    cursor.close()
    conn.close()


# --- Inhabilitar / reactivar usuario ---
def cambiar_estado_usuario(id_usuario, activo: bool):
    conn = get_connection()
    cursor = conn.cursor()
    sql = "UPDATE usuarios SET activo = %s WHERE id_usuario = %s"
    cursor.execute(sql, (1 if activo else 0, id_usuario))
    if cursor.rowcount == 0:
        cursor.close()
        conn.close()
        raise ValueError("Usuario no encontrado")
    conn.commit()
    cursor.close()
    conn.close()


# --- Reset de contraseña (admin define la nueva) ---
def resetear_password(id_usuario, nueva_contraseña):
    conn = get_connection()
    cursor = conn.cursor()
    salt = bcrypt.gensalt()
    hashed_pw = bcrypt.hashpw(nueva_contraseña.encode('utf-8'), salt)
    sql = "UPDATE usuarios SET contraseña = %s WHERE id_usuario = %s"
    cursor.execute(sql, (hashed_pw.decode('utf-8'), id_usuario))
    if cursor.rowcount == 0:
        cursor.close()
        conn.close()
        raise ValueError("Usuario no encontrado")
    conn.commit()
    cursor.close()
    conn.close()
