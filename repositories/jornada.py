"""Jornada laboral única de STR: turnos, turno de noche, feriados y cálculo de horas.

Reglas:
- Cada turno (día y noche) tiene una franja corrida por día de la semana.
- El turno de noche puede cruzar la medianoche.
- Un feriado es una fecha del calendario: sus horas no cuentan en ningún turno.
- El turno de noche solo cuenta mientras su interruptor está activo.
- Sin ningún día configurado en el turno de día no hay jornada: se calcula en
  horas corridas, como antes.
"""

from datetime import date, datetime, time as dtime, timedelta

import holidays

from database import get_connection
from repositories.horarios import DIAS, _a_minutos, _a_texto

PAIS = "CL"
ROLES_CONFIGURAN_JORNADA = {"admin", "directivo"}
TURNOS = ("dia", "noche")
# Tope de días que se recorren al calcular (evita ciclos sin fin)
MAX_DIAS = 3660


class Jornada:
    """Foto de la configuración, para calcular sin volver a consultar la BD."""

    def __init__(self, turnos=None, cambios_noche=None, ajustes=None):
        # turnos: {('dia'|'noche', dia_semana): (inicio_min, fin_min)}
        self.turnos = turnos or {}
        # cambios_noche: [(fecha_hora, activo)] en orden cronológico
        self.cambios_noche = cambios_noche or []
        # ajustes: {date: 'agregar'|'quitar'}
        self.ajustes = ajustes or {}
        self._feriados = {}

    @property
    def configurada(self):
        return any(turno == "dia" for turno, _ in self.turnos)

    @property
    def noche_activa(self):
        return bool(self.cambios_noche and self.cambios_noche[-1][1])

    def es_feriado(self, fecha: date):
        ajuste = self.ajustes.get(fecha)
        if ajuste:
            return ajuste == "agregar"
        if fecha.year not in self._feriados:
            self._feriados[fecha.year] = set(
                holidays.country_holidays(PAIS, years=fecha.year).keys()
            )
        return fecha in self._feriados[fecha.year]

    def _periodos_noche(self):
        """Periodos (desde, hasta) en que el interruptor estuvo activo."""
        periodos, desde = [], None
        for momento, activo in self.cambios_noche:
            if activo and desde is None:
                desde = momento
            elif not activo and desde is not None:
                periodos.append((desde, momento))
                desde = None
        if desde is not None:
            periodos.append((desde, datetime.max))
        return periodos

    def _franjas_noche(self, fecha: date):
        """Tramos del turno de noche que caen dentro de la fecha."""
        base = datetime.combine(fecha, dtime.min)
        tramos = []
        propio = self.turnos.get(("noche", fecha.weekday()))
        if propio:
            ini, fin = propio
            tramos.append((ini, fin if fin > ini else 1440))
        # Cola del turno que empezó el día anterior y cruzó la medianoche
        anterior = self.turnos.get(("noche", (fecha.weekday() - 1) % 7))
        if anterior and anterior[1] <= anterior[0] and anterior[1] > 0:
            tramos.append((0, anterior[1]))
        return [
            (base + timedelta(minutes=i), base + timedelta(minutes=f))
            for i, f in tramos
        ]

    def tramos(self, fecha: date, periodos_noche):
        """Tramos laborables de una fecha, unidos y ordenados.

        `periodos_noche` limita cuándo cuenta el turno de noche.
        """
        if self.es_feriado(fecha):
            return []
        tramos = []
        dia = self.turnos.get(("dia", fecha.weekday()))
        if dia:
            base = datetime.combine(fecha, dtime.min)
            tramos.append(
                (base + timedelta(minutes=dia[0]), base + timedelta(minutes=dia[1]))
            )
        for ini, fin in self._franjas_noche(fecha):
            for desde, hasta in periodos_noche:
                a, b = max(ini, desde), min(fin, hasta)
                if a < b:
                    tramos.append((a, b))
        unidos = []
        for ini, fin in sorted(tramos):
            if unidos and ini <= unidos[-1][1]:
                unidos[-1] = (unidos[-1][0], max(unidos[-1][1], fin))
            else:
                unidos.append((ini, fin))
        return unidos

    def _periodos_segun_interruptor_actual(self):
        return [(datetime.min, datetime.max)] if self.noche_activa else []

    def sumar_horas(self, inicio: datetime, horas):
        """Fecha en que se completan `horas` de jornada desde `inicio`.

        Usa el estado actual del interruptor. None si no se alcanza a completar.
        """
        periodos = self._periodos_segun_interruptor_actual()
        restante = timedelta(hours=float(horas))
        for n in range(MAX_DIAS):
            fecha = inicio.date() + timedelta(days=n)
            for ini, fin in self.tramos(fecha, periodos):
                ini = max(ini, inicio)
                if ini >= fin:
                    continue
                if restante <= fin - ini:
                    return ini + restante
                restante -= fin - ini
        return None

    def horas_entre(self, inicio: datetime, fin: datetime):
        """Horas de jornada transcurridas, según el interruptor de cada momento."""
        if fin <= inicio:
            return 0.0
        periodos = self._periodos_noche()
        total = timedelta()
        for n in range(min((fin.date() - inicio.date()).days + 1, MAX_DIAS)):
            fecha = inicio.date() + timedelta(days=n)
            for a, b in self.tramos(fecha, periodos):
                a, b = max(a, inicio), min(b, fin)
                if a < b:
                    total += b - a
        return total.total_seconds() / 3600.0

    def motivo_fuera_de_jornada(self, fecha: date, inicio_min: int, fin_min: int):
        """None si el rango queda completo dentro de la jornada; si no, el motivo."""
        if not self.configurada:
            return None
        if self.es_feriado(fecha):
            return "La fecha es feriado"
        base = datetime.combine(fecha, dtime.min)
        desde = base + timedelta(minutes=inicio_min)
        hasta = base + timedelta(minutes=fin_min)
        tramos = self.tramos(fecha, self._periodos_segun_interruptor_actual())
        if not tramos:
            return f"El {DIAS[fecha.weekday()]} no es un día laborable"
        if any(a <= desde and hasta <= b for a, b in tramos):
            return None
        texto = ", ".join(
            f"{a.strftime('%H:%M')} a {'24:00' if b.date() > fecha else b.strftime('%H:%M')}"
            for a, b in tramos
        )
        return f"El horario queda fuera de la jornada de ese día ({texto})"


# ------------------------------------------------------------------
# Base de datos
# ------------------------------------------------------------------
def cargar() -> Jornada:
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT turno, dia_semana, inicio, fin FROM jornada_turnos")
    turnos = {
        (f["turno"], f["dia_semana"]): (_a_minutos(f["inicio"]), _a_minutos(f["fin"]))
        for f in cursor.fetchall()
    }
    cursor.execute("SELECT activo, fecha FROM jornada_turno_noche ORDER BY fecha, id")
    cambios = [(f["fecha"], bool(f["activo"])) for f in cursor.fetchall()]
    cursor.execute("SELECT fecha, tipo FROM jornada_feriados")
    ajustes = {f["fecha"]: f["tipo"] for f in cursor.fetchall()}
    cursor.close()
    conn.close()
    return Jornada(turnos, cambios, ajustes)


def configuracion():
    """Configuración completa para la pantalla."""
    j = cargar()

    def semana(turno):
        dias = []
        for i in range(7):
            franja = j.turnos.get((turno, i))
            dias.append(
                {
                    "dia_semana": i,
                    "trabaja": franja is not None,
                    "inicio": _a_texto(franja[0]) if franja else None,
                    "fin": _a_texto(franja[1]) if franja else None,
                }
            )
        return dias

    return {
        "configurada": j.configurada,
        "turno_noche_activo": j.noche_activa,
        "dia": semana("dia"),
        "noche": semana("noche"),
    }


def _validar_turno(turno, dias):
    etiqueta = "Turno de día" if turno == "dia" else "Turno de noche"
    if not isinstance(dias, list) or len(dias) != 7:
        raise ValueError(f"{etiqueta}: debe incluir los 7 días de la semana")
    filas, vistos = [], set()
    for d in dias:
        if not isinstance(d, dict):
            raise ValueError("Formato de jornada inválido")
        dia = d.get("dia_semana")
        if not isinstance(dia, int) or isinstance(dia, bool) or not 0 <= dia <= 6:
            raise ValueError("Día de la semana inválido")
        if dia in vistos:
            raise ValueError("Hay un día de la semana repetido")
        vistos.add(dia)
        if not d.get("trabaja"):
            continue
        nombre = DIAS[dia]
        ini, fin = _a_minutos(d.get("inicio")), _a_minutos(d.get("fin"))
        if ini is None or fin is None:
            raise ValueError(f"{etiqueta}, {nombre}: faltan las horas")
        if ini == fin:
            raise ValueError(f"{etiqueta}, {nombre}: el inicio y el término no pueden ser iguales")
        if turno == "dia" and fin < ini:
            raise ValueError(f"{etiqueta}, {nombre}: debe terminar después de empezar")
        filas.append((turno, dia, _a_texto(ini), _a_texto(fin)))
    return filas


def guardar_turnos(dias_turno_dia, dias_turno_noche):
    filas = _validar_turno("dia", dias_turno_dia) + _validar_turno("noche", dias_turno_noche)
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("DELETE FROM jornada_turnos")
        for fila in filas:
            cursor.execute(
                "INSERT INTO jornada_turnos (turno, dia_semana, inicio, fin) VALUES (%s, %s, %s, %s)",
                fila,
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()


def cambiar_turno_noche(activo: bool, id_usuario: int):
    """Registra el cambio del interruptor. Devuelve False si ya estaba así."""
    if cargar().noche_activa == activo:
        return False
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO jornada_turno_noche (activo, fecha, id_usuario) VALUES (%s, NOW(), %s)",
        (1 if activo else 0, id_usuario),
    )
    conn.commit()
    cursor.close()
    conn.close()
    return True


def listar_feriados(anio: int):
    """Feriados del año: los del calendario y los agregados, marcando los quitados."""
    j = cargar()
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute(
        "SELECT fecha, tipo, descripcion FROM jornada_feriados WHERE YEAR(fecha) = %s",
        (anio,),
    )
    ajustes = {f["fecha"]: f for f in cursor.fetchall()}
    cursor.close()
    conn.close()

    calendario = holidays.country_holidays(PAIS, years=anio, language="es")
    fechas = set(calendario.keys()) | set(ajustes.keys())
    return [
        {
            "fecha": f.isoformat(),
            "descripcion": calendario.get(f) or ajustes[f]["descripcion"] or "Día no laborable",
            "origen": "calendario" if f in calendario else "manual",
            "activo": j.es_feriado(f),
        }
        for f in sorted(fechas)
    ]


def _es_de_calendario(fecha: date):
    return fecha in holidays.country_holidays(PAIS, years=fecha.year)


def agregar_feriado(fecha: date, descripcion, id_usuario: int):
    """Marca la fecha como no laborable (o restaura un feriado quitado)."""
    conn = get_connection()
    cursor = conn.cursor()
    if _es_de_calendario(fecha):
        cursor.execute("DELETE FROM jornada_feriados WHERE fecha = %s", (fecha,))
    else:
        cursor.execute(
            """
            REPLACE INTO jornada_feriados (fecha, tipo, descripcion, id_usuario)
            VALUES (%s, 'agregar', %s, %s)
            """,
            (fecha, (descripcion or "").strip()[:150] or None, id_usuario),
        )
    conn.commit()
    cursor.close()
    conn.close()


def quitar_feriado(fecha: date, id_usuario: int):
    """La fecha vuelve a ser laborable."""
    conn = get_connection()
    cursor = conn.cursor()
    if _es_de_calendario(fecha):
        cursor.execute(
            """
            REPLACE INTO jornada_feriados (fecha, tipo, descripcion, id_usuario)
            VALUES (%s, 'quitar', NULL, %s)
            """,
            (fecha, id_usuario),
        )
    else:
        cursor.execute("DELETE FROM jornada_feriados WHERE fecha = %s", (fecha,))
    conn.commit()
    cursor.close()
    conn.close()


# ------------------------------------------------------------------
# Plazos de tickets
# ------------------------------------------------------------------
def calcular_limite(desde: datetime, horas, jornada: Jornada = None):
    """(fecha_limite, plazo_en_jornada) para un SLA de `horas` desde `desde`."""
    if horas is None:
        return None, 0
    j = jornada or cargar()
    if j.configurada:
        limite = j.sumar_horas(desde, horas)
        if limite:
            return limite.replace(microsecond=0), 1
    return desde + timedelta(hours=float(horas)), 0


def agregar_avance_sla(tickets, ahora: datetime):
    """Agrega `sla_porcentaje_usado` a los tickets cuyo plazo se mide en jornada."""
    medibles = [
        t for t in tickets
        if t and t.get("plazo_en_jornada")
        and t.get("fecha_limite_resolucion") and t.get("tiempo_objetivo_horas")
    ]
    if not medibles:
        return
    j = cargar()
    for t in medibles:
        limite = t["fecha_limite_resolucion"]
        if ahora >= limite:
            usado = 1.0
        else:
            restante = j.horas_entre(ahora, limite)
            usado = 1 - restante / float(t["tiempo_objetivo_horas"])
            # Antes del límite nunca se muestra como vencido
            usado = min(max(usado, 0.0), 0.999)
        t["sla_porcentaje_usado"] = round(usado, 3)
