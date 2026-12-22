from datetime import datetime, timedelta, time as dtime
from database import get_connection

DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
ROLES_CON_HORARIO = {"soporte", "admin"}


def _a_minutos(valor):
    """TIME de MySQL (timedelta) o 'HH:MM' -> minutos desde medianoche."""
    if valor is None or valor == "":
        return None
    if isinstance(valor, timedelta):
        return int(valor.total_seconds() // 60)
    if isinstance(valor, dtime):
        return valor.hour * 60 + valor.minute
    partes = str(valor).split(":")
    if len(partes) < 2:
        raise ValueError(f"Hora inválida: {valor}")
    h, m = int(partes[0]), int(partes[1])
    if not (0 <= h <= 23 and 0 <= m <= 59):
        raise ValueError(f"Hora inválida: {valor}")
    return h * 60 + m


def _a_texto(minutos):
    if minutos is None:
        return None
    return f"{minutos // 60:02d}:{minutos % 60:02d}"


def _franjas_del_dia(fila):
    """Franjas (inicio, fin) en minutos de un día configurado."""
    if not fila["atiende"]:
        return []
    franjas = []
    for i in (1, 2):
        ini, fin = _a_minutos(fila[f"inicio_{i}"]), _a_minutos(fila[f"fin_{i}"])
        if ini is not None and fin is not None:
            franjas.append((ini, fin))
    return franjas


def obtener_horario(id_usuario):
    """Horario semanal del usuario (7 días) o None si nunca lo configuró."""
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute(
        """
        SELECT dia_semana, atiende, inicio_1, fin_1, inicio_2, fin_2
        FROM horarios_disponibilidad
        WHERE id_usuario = %s
        ORDER BY dia_semana
        """,
        (id_usuario,),
    )
    filas = cursor.fetchall()
    cursor.close()
    conn.close()
    if not filas:
        return None
    return [
        {
            "dia_semana": f["dia_semana"],
            "dia": DIAS[f["dia_semana"]],
            "atiende": bool(f["atiende"]),
            "inicio_1": _a_texto(_a_minutos(f["inicio_1"])),
            "fin_1": _a_texto(_a_minutos(f["fin_1"])),
            "inicio_2": _a_texto(_a_minutos(f["inicio_2"])),
            "fin_2": _a_texto(_a_minutos(f["fin_2"])),
        }
        for f in filas
    ]


def _validar_dias(dias):
    """Valida y normaliza los 7 días recibidos. Lanza ValueError si hay un error."""
    if not isinstance(dias, list) or len(dias) != 7:
        raise ValueError("El horario debe incluir los 7 días de la semana")
    normalizados = {}
    for d in dias:
        if not isinstance(d, dict):
            raise ValueError("Formato de horario inválido")
        dia = d.get("dia_semana")
        if not isinstance(dia, int) or isinstance(dia, bool) or not 0 <= dia <= 6:
            raise ValueError("Día de la semana inválido")
        if dia in normalizados:
            raise ValueError("Hay un día de la semana repetido")
        nombre = DIAS[dia]
        atiende = bool(d.get("atiende"))
        if not atiende:
            normalizados[dia] = (0, None, None, None, None)
            continue
        ini1, fin1 = _a_minutos(d.get("inicio_1")), _a_minutos(d.get("fin_1"))
        if ini1 is None or fin1 is None:
            raise ValueError(f"{nombre.capitalize()}: falta la primera franja")
        if ini1 >= fin1:
            raise ValueError(f"{nombre.capitalize()}: la primera franja debe terminar después de empezar")
        ini2, fin2 = _a_minutos(d.get("inicio_2")), _a_minutos(d.get("fin_2"))
        if (ini2 is None) != (fin2 is None):
            raise ValueError(f"{nombre.capitalize()}: la segunda franja está incompleta")
        if ini2 is not None:
            if ini2 >= fin2:
                raise ValueError(f"{nombre.capitalize()}: la segunda franja debe terminar después de empezar")
            if ini2 < fin1:
                raise ValueError(f"{nombre.capitalize()}: la segunda franja debe empezar después de terminar la primera")
        normalizados[dia] = (1, ini1, fin1, ini2, fin2)
    return normalizados


def guardar_horario(id_usuario, dias):
    normalizados = _validar_dias(dias)
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "DELETE FROM horarios_disponibilidad WHERE id_usuario = %s", (id_usuario,)
        )
        for dia, (atiende, ini1, fin1, ini2, fin2) in sorted(normalizados.items()):
            cursor.execute(
                """
                INSERT INTO horarios_disponibilidad
                    (id_usuario, dia_semana, atiende, inicio_1, fin_1, inicio_2, fin_2)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    id_usuario, dia, atiende,
                    _a_texto(ini1), _a_texto(fin1), _a_texto(ini2), _a_texto(fin2),
                ),
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()


def eliminar_horario(id_usuario):
    """Quita el horario: el usuario vuelve a considerarse siempre disponible."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "DELETE FROM horarios_disponibilidad WHERE id_usuario = %s", (id_usuario,)
    )
    conn.commit()
    cursor.close()
    conn.close()


def calcular_disponibilidad(id_usuario, ahora=None):
    """Disponibilidad del usuario en `ahora` (por defecto, el momento actual).

    Devuelve {configurado, disponible, vuelve}. `vuelve` es 'YYYY-MM-DD HH:MM'
    de la próxima franja, o None si no hay ninguna en los próximos 7 días.
    Sin horario configurado se considera siempre disponible.
    """
    ahora = ahora or datetime.now()
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute(
        """
        SELECT dia_semana, atiende, inicio_1, fin_1, inicio_2, fin_2
        FROM horarios_disponibilidad WHERE id_usuario = %s
        """,
        (id_usuario,),
    )
    filas = {f["dia_semana"]: f for f in cursor.fetchall()}
    cursor.close()
    conn.close()

    if not filas:
        return {"configurado": False, "disponible": True, "vuelve": None}

    minuto_actual = ahora.hour * 60 + ahora.minute
    hoy = filas.get(ahora.weekday())
    franjas_hoy = _franjas_del_dia(hoy) if hoy else []
    if any(ini <= minuto_actual < fin for ini, fin in franjas_hoy):
        return {"configurado": True, "disponible": True, "vuelve": None}

    # Próxima franja: lo que queda de hoy y luego los 7 días siguientes
    for ini, _fin in sorted(franjas_hoy):
        if ini > minuto_actual:
            return {
                "configurado": True,
                "disponible": False,
                "vuelve": ahora.strftime("%Y-%m-%d") + " " + _a_texto(ini),
            }
    for offset in range(1, 8):
        fecha = ahora + timedelta(days=offset)
        fila = filas.get(fecha.weekday())
        franjas = sorted(_franjas_del_dia(fila)) if fila else []
        if franjas:
            return {
                "configurado": True,
                "disponible": False,
                "vuelve": fecha.strftime("%Y-%m-%d") + " " + _a_texto(franjas[0][0]),
            }
    return {"configurado": True, "disponible": False, "vuelve": None}
