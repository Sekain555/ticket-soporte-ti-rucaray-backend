import re
from datetime import date, datetime
from fastapi import FastAPI, HTTPException, Request, Query
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from mysql.connector import errors as mysql_errors
from repositories import (
    cambios_estado,
    ticket_feed,
    tickets,
    usuarios,
    mantenciones,
    mantencion_feed,
    dispositivos,
    auditoria,
    sla,
    tipos_dispositivo,
    eventos,
    horarios,
    jornada,
    tokens_api,
)
from services import auth
from version import __version__
from repositories import notificaciones as notif_repo

app = FastAPI(title="Tickets API", version=__version__)

origins = [
    "http://localhost:8100",  # Ionic local
    "http://192.168.4.195:8100",  # IP local de tu dispositivo móvil
    "http://127.0.0.1:8100",  # a veces Ionic sirve con 127
    "http://192.168.4.246:2000",
]

@app.middleware("http")
async def token_api_solo_lectura(request: Request, call_next):
    """Con un token de acceso no se puede modificar nada, en ningún endpoint.

    Cada consulta hecha con token queda registrada, y la respuesta avisa en
    X-Token-Dias-Restantes cuando está por vencer.
    """
    token_api = request.headers.get(auth.HEADER_TOKEN_API)
    if not token_api:
        return await call_next(request)

    if request.method not in ("GET", "HEAD", "OPTIONS"):
        respuesta = JSONResponse(
            status_code=403, content={"detail": "El token es de solo lectura"}
        )
    else:
        respuesta = await call_next(request)

    dias = getattr(request.state, "token_dias_restantes", None)
    if dias is not None and dias <= tokens_api.DIAS_AVISO:
        respuesta.headers["X-Token-Dias-Restantes"] = str(dias)

    await run_in_threadpool(_registrar_uso_token, request, token_api, respuesta.status_code)
    return respuesta


def _registrar_uso_token(request: Request, token_api: str, codigo: int) -> None:
    ruta = request.url.path
    ticket = re.match(r"^/tickets/(\d+)", ruta)
    if request.url.query:
        ruta = f"{ruta}?{request.url.query}"
    try:
        tokens_api.registrar_uso(
            token_api, ruta, int(ticket.group(1)) if ticket else None, codigo
        )
    except Exception as e:
        # El registro no debe dejar sin respuesta a la consulta
        print("Error al registrar el uso del token:", repr(e))


app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=[
        "Authorization",
        "Content-Type",
    ],
)


@app.get("/")
def home():
    return {"message": "API de Soporte TI funcionando"}


@app.get("/version")
def get_version():
    return {"service": "tickets-backend", "version": __version__, "api": "v1"}


# Login
@app.post("/login")
def login(data: dict):
    try:
        user = usuarios.autenticar_usuario(data["usuario"], data["contraseña"])
    except PermissionError:
        raise HTTPException(status_code=401, detail="Usuario inhabilitado. Contacta a un administrador.")

    if not user:
        raise HTTPException(status_code=401, detail="Usuario o contraseña incorrectos")
    token = auth.crear_token(user)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": user["id_usuario"],
            "nombre": user["nombre"],
            "apellido": user["apellido"],
            "correo": user["correo"],
            "usuario": user["usuario"],
            "rol": user["rol"],
        },
    }


# Crear usuario — ahora protegido, solo admin
@app.post("/usuarios")
def crear_usuario_endpoint(data: dict, request: Request):
    current_user = auth.obtener_usuario_desde_request(request)
    if current_user["rol"] != "admin":
        raise HTTPException(status_code=403, detail="No autorizado")

    requeridos = ("nombre", "apellido", "correo", "usuario", "contraseña", "rol")
    faltantes = [c for c in requeridos if not str(data.get(c) or "").strip()]
    if faltantes:
        raise HTTPException(
            status_code=400, detail=f"Campos obligatorios: {', '.join(faltantes)}"
        )
    if data["rol"] not in usuarios.ROLES_VALIDOS:
        raise HTTPException(status_code=400, detail="Rol inválido")
    if len(data["contraseña"]) < 6:
        raise HTTPException(
            status_code=400, detail="La contraseña debe tener al menos 6 caracteres"
        )

    try:
        id_usuario = usuarios.crear_usuario(
            data["nombre"],
            data["apellido"],
            data["correo"],
            data["usuario"],
            data["contraseña"],
            data["rol"],
            data.get("departamento"),
            data.get("puesto"),
        )
    except mysql_errors.IntegrityError:
        raise HTTPException(
            status_code=409, detail="Ya existe un usuario con ese usuario o correo"
        )
    auditoria.registrar_accion(
        id_usuario_admin=current_user["id_usuario"],
        accion="crear_usuario",
        entidad_tipo="usuario",
        entidad_id=id_usuario,
        detalle=f"Usuario creado: {data['usuario']} (rol: {data['rol']})",
    )
    return {"id_usuario": id_usuario}


# Editar usuario
@app.patch("/usuarios/{id_usuario}")
def editar_usuario_endpoint(id_usuario: int, data: dict, request: Request):
    current_user = auth.obtener_usuario_desde_request(request)
    if current_user["rol"] != "admin":
        raise HTTPException(status_code=403, detail="No autorizado")

    if "rol" in data:
        if data["rol"] not in usuarios.ROLES_VALIDOS:
            raise HTTPException(status_code=400, detail="Rol inválido")
        if id_usuario == current_user["id_usuario"] and data["rol"] != current_user["rol"]:
            raise HTTPException(
                status_code=400, detail="No puedes cambiar tu propio rol"
            )

    try:
        usuarios.editar_usuario(id_usuario, data)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except mysql_errors.IntegrityError:
        raise HTTPException(
            status_code=409, detail="Ya existe un usuario con ese usuario o correo"
        )

    auditoria.registrar_accion(
        id_usuario_admin=current_user["id_usuario"],
        accion="editar_usuario",
        entidad_tipo="usuario",
        entidad_id=id_usuario,
        detalle=f"Campos editados: {', '.join(data.keys())}",
    )
    if "rol" in data:
        auditoria.registrar_accion(
            id_usuario_admin=current_user["id_usuario"],
            accion="cambiar_rol",
            entidad_tipo="usuario",
            entidad_id=id_usuario,
            detalle=f"Nuevo rol: {data['rol']}",
        )
    return {"status": "actualizado", "id_usuario": id_usuario}


# Inhabilitar / reactivar usuario
@app.patch("/usuarios/{id_usuario}/estado")
def cambiar_estado_usuario_endpoint(id_usuario: int, data: dict, request: Request):
    current_user = auth.obtener_usuario_desde_request(request)
    if current_user["rol"] != "admin":
        raise HTTPException(status_code=403, detail="No autorizado")

    activo = data.get("activo")
    if not isinstance(activo, bool):
        raise HTTPException(
            status_code=400, detail="Se requiere el campo 'activo' (true/false)"
        )
    if id_usuario == current_user["id_usuario"] and not activo:
        raise HTTPException(
            status_code=400, detail="No puedes inhabilitar tu propia cuenta"
        )

    try:
        usuarios.cambiar_estado_usuario(id_usuario, activo)
        auditoria.registrar_accion(
            id_usuario_admin=current_user["id_usuario"],
            accion="reactivar_usuario" if activo else "inhabilitar_usuario",
            entidad_tipo="usuario",
            entidad_id=id_usuario,
        )
        return {"status": "actualizado", "id_usuario": id_usuario, "activo": activo}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


# Reset de contraseña (admin define la nueva)
@app.patch("/usuarios/{id_usuario}/password")
def resetear_password_endpoint(id_usuario: int, data: dict, request: Request):
    current_user = auth.obtener_usuario_desde_request(request)
    if current_user["rol"] != "admin":
        raise HTTPException(status_code=403, detail="No autorizado")

    nueva_contraseña = data.get("contraseña")
    if not nueva_contraseña or len(nueva_contraseña) < 6:
        raise HTTPException(
            status_code=400, detail="La contraseña debe tener al menos 6 caracteres"
        )

    try:
        usuarios.resetear_password(id_usuario, nueva_contraseña)
        auditoria.registrar_accion(
            id_usuario_admin=current_user["id_usuario"],
            accion="reset_password",
            entidad_tipo="usuario",
            entidad_id=id_usuario,
        )
        return {"status": "actualizado", "id_usuario": id_usuario}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


# Listar auditoría (solo admin)
@app.get("/auditoria")
def listar_auditoria_endpoint(
    request: Request,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    current_user = auth.obtener_usuario_desde_request(request)
    if current_user["rol"] != "admin":
        raise HTTPException(status_code=403, detail="No autorizado")
    return auditoria.listar_auditoria(limit=limit, offset=offset)


# Token de solo lectura del servidor MCP: solo admin, con sesión iniciada
def _admin_para_token(request: Request) -> dict:
    if request.headers.get(auth.HEADER_TOKEN_API):
        raise HTTPException(status_code=403, detail="Requiere iniciar sesión")
    current_user = auth.obtener_usuario_desde_request(request)
    if current_user["rol"] != "admin":
        raise HTTPException(status_code=403, detail="No autorizado")
    return current_user


@app.post("/tokens")
def emitir_token_endpoint(request: Request):
    current_user = _admin_para_token(request)
    nuevo = tokens_api.emitir(current_user["id_usuario"])
    auditoria.registrar_accion(
        current_user["id_usuario"],
        "emitir_token",
        "token_api",
        nuevo["id_token"],
        detalle=f"Token de {nuevo['alcance']} hasta {nuevo['fecha_expiracion']}",
    )
    return nuevo


@app.delete("/tokens")
def revocar_token_endpoint(request: Request):
    current_user = _admin_para_token(request)
    anulados = tokens_api.revocar(current_user["id_usuario"])
    if anulados:
        auditoria.registrar_accion(
            current_user["id_usuario"],
            "revocar_token",
            "token_api",
            detalle=f"Tokens anulados: {anulados}",
        )
    return {"anulados": anulados}


@app.get("/tokens")
def listar_tokens_endpoint(request: Request):
    _admin_para_token(request)
    return tokens_api.listar()


@app.get("/tokens/{id_token}/usos")
def listar_usos_token_endpoint(
    id_token: int,
    request: Request,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    _admin_para_token(request)
    return tokens_api.listar_usos(id_token, limit=limit, offset=offset)


@app.delete("/tokens/{id_token}")
def revocar_un_token_endpoint(id_token: int, request: Request):
    current_user = _admin_para_token(request)
    if not tokens_api.revocar_por_id(id_token):
        raise HTTPException(status_code=404, detail="No hay un token activo con ese número")
    auditoria.registrar_accion(
        current_user["id_usuario"], "revocar_token", "token_api", id_token
    )
    return {"anulados": 1}


# Catálogo de acciones del historial (filtros y etiquetas)
@app.get("/historial/acciones")
def listar_acciones_historial_endpoint(request: Request):
    auth.obtener_payload(request)
    return eventos.listar_acciones()


# Historial de acciones de un usuario (el propio, o cualquiera si es admin)
@app.get("/usuarios/{id_usuario}/historial")
def historial_usuario_endpoint(
    id_usuario: int,
    request: Request,
    accion: str = Query(None),
    entidad_tipo: str = Query(None),
    desde: str = Query(None, description="YYYY-MM-DD"),
    hasta: str = Query(None, description="YYYY-MM-DD"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    current_user = auth.obtener_usuario_desde_request(request)
    if current_user["rol"] != "admin" and current_user["id_usuario"] != id_usuario:
        raise HTTPException(status_code=403, detail="No autorizado")

    if accion and accion not in eventos.ACCIONES:
        raise HTTPException(status_code=400, detail="Acción inválida")
    if entidad_tipo and entidad_tipo not in eventos.ENTIDADES:
        raise HTTPException(status_code=400, detail="Tipo de entidad inválido")
    for nombre, valor in (("desde", desde), ("hasta", hasta)):
        if valor:
            try:
                datetime.strptime(valor, "%Y-%m-%d")
            except ValueError:
                raise HTTPException(
                    status_code=400, detail=f"Fecha '{nombre}' inválida, usa AAAA-MM-DD"
                )

    return eventos.listar_eventos_usuario(
        id_usuario=id_usuario,
        accion=accion,
        entidad_tipo=entidad_tipo,
        desde=desde,
        hasta=hasta,
        limit=limit,
        offset=offset,
    )


# Horario de disponibilidad: cada persona de soporte o admin gestiona el suyo
def _usuario_con_horario(request: Request):
    current_user = auth.obtener_usuario_desde_request(request)
    if current_user["rol"] not in horarios.ROLES_CON_HORARIO:
        raise HTTPException(status_code=403, detail="No autorizado")
    return current_user


@app.get("/horario")
def obtener_mi_horario_endpoint(request: Request):
    current_user = _usuario_con_horario(request)
    return {"horario": horarios.obtener_horario(current_user["id_usuario"])}


@app.put("/horario")
def guardar_mi_horario_endpoint(data: dict, request: Request):
    current_user = _usuario_con_horario(request)
    try:
        horarios.guardar_horario(current_user["id_usuario"], data.get("dias"))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"horario": horarios.obtener_horario(current_user["id_usuario"])}


@app.delete("/horario")
def eliminar_mi_horario_endpoint(request: Request):
    current_user = _usuario_con_horario(request)
    horarios.eliminar_horario(current_user["id_usuario"])
    return {"horario": None}


# Disponibilidad actual de un usuario (para advertir al asignar o ver un ticket)
@app.get("/usuarios/{id_usuario}/disponibilidad")
def disponibilidad_usuario_endpoint(id_usuario: int, request: Request):
    auth.obtener_payload(request)
    return horarios.calcular_disponibilidad(id_usuario)


# Jornada laboral: la configuran admin y directivo
def _usuario_que_configura_jornada(request: Request):
    current_user = auth.obtener_usuario_desde_request(request)
    if current_user["rol"] not in jornada.ROLES_CONFIGURAN_JORNADA:
        raise HTTPException(status_code=403, detail="No autorizado")
    return current_user


def _auditar_jornada(current_user, accion, detalle):
    auditoria.registrar_accion(
        id_usuario_admin=current_user["id_usuario"],
        accion=accion,
        entidad_tipo="jornada",
        detalle=detalle,
    )


def _fecha_iso(valor):
    try:
        fecha = date.fromisoformat(str(valor))
    except ValueError:
        raise HTTPException(status_code=400, detail="Fecha inválida (usa AAAA-MM-DD)")
    if not 2000 <= fecha.year <= 2100:
        raise HTTPException(status_code=400, detail="Año fuera de rango")
    return fecha


@app.get("/jornada")
def obtener_jornada_endpoint(request: Request):
    _usuario_que_configura_jornada(request)
    return jornada.configuracion()


@app.put("/jornada")
def guardar_jornada_endpoint(data: dict, request: Request):
    current_user = _usuario_que_configura_jornada(request)
    try:
        jornada.guardar_turnos(data.get("dia"), data.get("noche"))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    _auditar_jornada(current_user, "editar_jornada", "Turnos de la jornada actualizados")
    return jornada.configuracion()


@app.put("/jornada/turno-noche")
def cambiar_turno_noche_endpoint(data: dict, request: Request):
    current_user = _usuario_que_configura_jornada(request)
    activo = data.get("activo")
    if not isinstance(activo, bool):
        raise HTTPException(status_code=400, detail="Se requiere 'activo' (true o false)")
    if jornada.cambiar_turno_noche(activo, current_user["id_usuario"]):
        _auditar_jornada(
            current_user,
            "cambiar_turno_noche",
            "Turno de noche activado" if activo else "Turno de noche desactivado",
        )
    return jornada.configuracion()


@app.get("/jornada/feriados")
def listar_feriados_endpoint(request: Request, anio: int = Query(..., ge=2000, le=2100)):
    _usuario_que_configura_jornada(request)
    return jornada.listar_feriados(anio)


@app.post("/jornada/feriados")
def agregar_feriado_endpoint(data: dict, request: Request):
    current_user = _usuario_que_configura_jornada(request)
    fecha = _fecha_iso(data.get("fecha"))
    jornada.agregar_feriado(fecha, data.get("descripcion"), current_user["id_usuario"])
    _auditar_jornada(current_user, "agregar_feriado", f"Feriado agregado: {fecha}")
    return jornada.listar_feriados(fecha.year)


@app.delete("/jornada/feriados/{fecha}")
def quitar_feriado_endpoint(fecha: str, request: Request):
    current_user = _usuario_que_configura_jornada(request)
    dia = _fecha_iso(fecha)
    jornada.quitar_feriado(dia, current_user["id_usuario"])
    _auditar_jornada(current_user, "quitar_feriado", f"Feriado quitado: {dia}")
    return jornada.listar_feriados(dia.year)


# Aviso al agendar: ¿el rango queda fuera de la jornada?
@app.get("/jornada/verificar")
def verificar_jornada_endpoint(
    request: Request,
    fecha: str = Query(...),
    hora_inicio: str = Query(...),
    hora_fin: str = Query(...),
):
    auth.obtener_payload(request)
    dia = _fecha_iso(fecha)
    try:
        ini, fin = horarios._a_minutos(hora_inicio), horarios._a_minutos(hora_fin)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if ini is None or fin is None:
        raise HTTPException(status_code=400, detail="Se requieren hora_inicio y hora_fin")
    motivo = jornada.cargar().motivo_fuera_de_jornada(dia, ini, fin)
    return {"fuera_jornada": motivo is not None, "motivo": motivo}


def _ticket_con_disponibilidad(ticket):
    """Agrega la disponibilidad del técnico asignado (se calcula, no se guarda)."""
    if ticket:
        id_asignado = ticket.get("id_asignado")
        ticket["disponibilidad_asignado"] = (
            horarios.calcular_disponibilidad(id_asignado) if id_asignado else None
        )
    return ticket


# Listar usuarios
@app.get("/usuarios")
def listar_usuarios_endpoint(
    request: Request,
    rol: str = Query(None),
    incluir_inactivos: bool = Query(False),
):
    # La vista completa (con inactivos y datos de contacto) es solo para admin
    if incluir_inactivos:
        current_user = auth.obtener_usuario_desde_request(request)
        if current_user["rol"] != "admin":
            raise HTTPException(status_code=403, detail="No autorizado")
    return usuarios.listar_usuarios(rol=rol, incluir_inactivos=incluir_inactivos)


# Crear tickets
@app.post("/tickets/")
def crear_ticket_endpoint(ticket: dict, request: Request):
    try:
        current = auth.obtener_usuario_desde_request(request)
        id_ticket = tickets.crear_ticket(
            current["id_usuario"],
            ticket["titulo"],
            ticket["descripcion"],
            ticket["prioridad"],
            ticket.get("dispositivo"),
            ticket.get("tipo_problema"),
        )
        return {"id_ticket": id_ticket}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# Listar tickets
@app.get("/tickets/")
def listar_tickets_endpoint(
    request: Request,
    sort_by: str = Query(
        None,
        description="fecha_creacion | fecha_actualizacion | id_ticket | prioridad | fecha_limite_resolucion",
    ),
    order: str = Query(None),
    estado: str = Query(
        None,
        description="abierto | en_progreso | pendientes | resuelto | cerrado | todos. Con token, por defecto pendientes",
    ),
    limit: int = Query(
        10, ge=1, le=100, description="Cantidad de tickets por página (default 10)"
    ),
    offset: int = Query(
        0, ge=0, description="Desplazamiento para paginación (default 0)"
    ),
    search: str = Query(None, description="Búsqueda por título, descripción o ID"),
    asignado: str = Query(
        None,
        pattern="^(mi|sin_asignar)$",
        description="mi: asignados a quien consulta | sin_asignar",
    ),
):
    """Con token de acceso solo devuelve tickets de los sistemas configurados."""
    payload = auth.obtener_payload(request)
    rol = payload.get("rol")
    id_usuario = payload.get("sub")

    estado_norm = (estado or "").strip().lower()
    con_token = _con_token_api(request)
    if con_token:
        estado_norm = estado_norm or "pendientes"
        if not sort_by:
            sort_by, order = "fecha_limite_resolucion", order or "asc"

    if estado_norm in ("", "todos"):
        estado_param = None
    else:
        ALLOWED = {"abierto", "en_progreso", "pendientes", "resuelto", "cerrado"}
        estado_param = estado_norm if estado_norm in ALLOWED else None

    return tickets.listar_tickets(
        rol=rol,
        id_usuario=id_usuario,
        sort_by=sort_by,
        order=order,
        estado=estado_param,
        search=search,
        limit=limit,
        offset=offset,
        asignado=asignado,
        solo_sistemas=con_token,
    )


def _con_token_api(request: Request) -> bool:
    return bool(request.headers.get(auth.HEADER_TOKEN_API))


def _usuario_que_ve_ticket(request: Request, id_ticket: int) -> dict:
    """Exige sesión (o token) y que el ticket sea visible para quien pregunta."""
    current_user = auth.obtener_usuario_desde_request(request)
    visible = tickets.puede_ver_ticket(
        id_ticket,
        current_user["id_usuario"],
        current_user["rol"],
        solo_sistemas=_con_token_api(request),
    )
    if visible is None:
        raise HTTPException(status_code=404, detail="Ticket no encontrado")
    if not visible:
        raise HTTPException(status_code=403, detail="No tienes acceso a este ticket")
    return current_user


# Obtener ticket por ID
@app.get("/tickets/{id_ticket}")
def obtener_ticket_endpoint(id_ticket: int, request: Request):
    _usuario_que_ve_ticket(request, id_ticket)
    ticket = tickets.obtener_ticket(id_ticket)
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket no encontrado")
    if _con_token_api(request):
        # El asistente recibe el ticket completo en una sola consulta
        ticket["historial"] = ticket_feed.listar_feed(id_ticket)
        ticket["cambios_estado"] = cambios_estado.listar_cambios_estado(id_ticket)
    return _ticket_con_disponibilidad(ticket)


# Actualizar estado del ticket
@app.patch("/tickets/{id_ticket}/estado")
def actualizar_estado_ticket_endpoint(id_ticket: int, data: dict, request: Request):
    try:
        current_user = auth.obtener_usuario_desde_request(request)
        if current_user["rol"] not in ("admin", "soporte"):
            raise HTTPException(
                status_code=403,
                detail="No tienes permiso para cambiar el estado de un ticket",
            )

        nuevo_estado = data.get("nuevo_estado")
        if not nuevo_estado:
            raise HTTPException(status_code=400, detail="Se requiere el nuevo estado")

        comentario = data.get("comentario")
        if not comentario or not comentario.strip():
            raise HTTPException(
                status_code=400,
                detail="Se requiere un comentario para cerrar el ticket",
            )

        resultado_sla = tickets.actualizar_estado_ticket(
            id_ticket, nuevo_estado, current_user["id_usuario"], comentario
        )

        return {
            "status": "actualizado",
            "id_ticket": id_ticket,
            "nuevo_estado": nuevo_estado,
            "comentario": comentario,
            "resultado_sla": resultado_sla,
        }

    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Error al actualizar estado: {str(e)}"
        )


# Comentarios y actividades (feed)
@app.post("/tickets/{id_ticket}/feed")
def agregar_comentario_endpoint(id_ticket: int, data: dict, request: Request):
    # El autor es quien inició sesión, no el que envíe el cuerpo
    current_user = _usuario_que_ve_ticket(request, id_ticket)
    id_comentario = ticket_feed.agregar_comentario(
        id_ticket, "comentario", current_user["id_usuario"], data["comentario"]
    )
    return {"id_comentario": id_comentario}


@app.get("/tickets/{id_ticket}/feed")
def listar_feed_endpoint(id_ticket: int, request: Request):
    _usuario_que_ve_ticket(request, id_ticket)
    feed = ticket_feed.listar_feed(id_ticket)
    if not feed:
        raise HTTPException(status_code=404, detail="Feed no encontrado")
    return feed


# Cambios de estado
@app.get("/tickets/{id_ticket}/cambios-estado")
def listar_cambios_estado_endpoint(id_ticket: int, request: Request):
    _usuario_que_ve_ticket(request, id_ticket)
    return cambios_estado.listar_cambios_estado(id_ticket)


@app.patch("/tickets/{id_ticket}/tipo-problema")
def actualizar_tipo_problema_ticket_endpoint(
    id_ticket: int, data: dict, request: Request
):
    try:
        current_user = auth.obtener_usuario_desde_request(request)

        nuevo_tipo_problema = data.get("tipo_problema")
        if not nuevo_tipo_problema:
            raise HTTPException(
                status_code=400, detail="Se requiere el tipo de problema"
            )

        tickets.actualizar_tipo_problema_ticket(
            id_ticket=id_ticket,
            nuevo_tipo_problema=nuevo_tipo_problema,
            id_usuario=current_user["id_usuario"],
            rol=current_user["rol"],
        )

        return {
            "status": "actualizado",
            "id_ticket": id_ticket,
            "tipo_problema": nuevo_tipo_problema,
        }

    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Error al actualizar tipo de problema: {str(e)}"
        )


@app.patch("/tickets/{id_ticket}")
def editar_ticket_endpoint(id_ticket: int, data: dict, request: Request):
    try:
        current_user = auth.obtener_usuario_desde_request(request)
        tickets.editar_ticket(
            id_ticket=id_ticket,
            campos=data,
            id_usuario=current_user["id_usuario"],
            rol=current_user["rol"],
        )
        ticket = tickets.obtener_ticket(id_ticket)
        return _ticket_con_disponibilidad(ticket)
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        import traceback

        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


@app.patch("/tickets/{id_ticket}/asignar")
def asignar_ticket_endpoint(id_ticket: int, data: dict, request: Request):
    try:
        current_user = auth.obtener_usuario_desde_request(request)
        tickets.asignar_ticket(
            id_ticket=id_ticket,
            id_asignado=data.get("id_asignado"),
            id_usuario=current_user["id_usuario"],
            rol=current_user["rol"],
            comentario=data.get("comentario"),
        )
        ticket = tickets.obtener_ticket(id_ticket)
        return _ticket_con_disponibilidad(ticket)
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================
# Mantenciones
# ============================================================


@app.post("/mantenciones/")
def crear_mantencion_endpoint(data: dict, request: Request):
    try:
        current_user = auth.obtener_usuario_desde_request(request)

        titulo = data.get("titulo")
        if not titulo or not titulo.strip():
            raise HTTPException(status_code=400, detail="El título es obligatorio")

        fecha_propuesta = data.get("fecha_propuesta")
        hora_inicio = data.get("hora_inicio")
        hora_fin = data.get("hora_fin")

        if not fecha_propuesta or not hora_inicio or not hora_fin:
            raise HTTPException(
                status_code=400,
                detail="Se requieren fecha_propuesta, hora_inicio y hora_fin",
            )

        id_mantencion = mantenciones.crear_mantencion(
            id_usuario_solicitante=current_user["id_usuario"],
            titulo=titulo.strip(),
            descripcion=data.get("descripcion"),
            fecha_propuesta=fecha_propuesta,
            hora_inicio=hora_inicio,
            hora_fin=hora_fin,
        )
        return {"id_mantencion": id_mantencion}

    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Error al crear mantención: {str(e)}"
        )


@app.get("/mantenciones/")
def listar_mantenciones_endpoint(
    request: Request,
    estado: str = Query(
        None, description="propuesto | confirmado | reprogramado | cancelado"
    ),
    limit: int = Query(10, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    payload = auth.obtener_payload(request)
    rol = payload.get("rol")
    id_usuario = payload.get("sub")

    return mantenciones.listar_mantenciones(
        rol=rol,
        id_usuario=id_usuario,
        estado=estado,
        limit=limit,
        offset=offset,
    )


@app.get("/mantenciones/{id_mantencion}")
def obtener_mantencion_endpoint(id_mantencion: int, request: Request):
    auth.obtener_payload(request)  # valida token
    mantencion = mantenciones.obtener_mantencion(id_mantencion)
    if not mantencion:
        raise HTTPException(status_code=404, detail="Mantención no encontrada")
    return mantencion


@app.patch("/mantenciones/{id_mantencion}/estado")
def actualizar_estado_mantencion_endpoint(
    id_mantencion: int, data: dict, request: Request
):
    try:
        current_user = auth.obtener_usuario_desde_request(request)

        nuevo_estado = data.get("nuevo_estado")
        if not nuevo_estado:
            raise HTTPException(status_code=400, detail="Se requiere el nuevo estado")

        mantenciones.actualizar_estado_mantencion(
            id_mantencion=id_mantencion,
            nuevo_estado=nuevo_estado,
            id_usuario=current_user["id_usuario"],
            rol=current_user["rol"],
            notas_soporte=data.get("notas_soporte"),
        )

        return {
            "status": "actualizado",
            "id_mantencion": id_mantencion,
            "nuevo_estado": nuevo_estado,
        }

    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Error al actualizar estado: {str(e)}"
        )


# Feed de mantenciones


@app.post("/mantenciones/{id_mantencion}/feed")
def agregar_comentario_mantencion_endpoint(
    id_mantencion: int, data: dict, request: Request
):
    try:
        current_user = auth.obtener_usuario_desde_request(request)
        comentario = data.get("comentario", "").strip()
        if not comentario:
            raise HTTPException(status_code=400, detail="El comentario es obligatorio")
        # El directivo consulta las mantenciones ajenas, pero solo comenta en las propias
        if current_user["rol"] == "directivo":
            mantencion = mantenciones.obtener_mantencion(id_mantencion)
            if not mantencion or mantencion["id_usuario_solicitante"] != current_user["id_usuario"]:
                raise HTTPException(status_code=403, detail="No autorizado")
        id_feed = mantencion_feed.agregar_evento(
            id_mantencion, current_user["id_usuario"], "comentario", comentario
        )
        return {"id_feed": id_feed}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/mantenciones/{id_mantencion}/feed")
def listar_feed_mantencion_endpoint(id_mantencion: int, request: Request):
    auth.obtener_payload(request)
    return mantencion_feed.listar_feed(id_mantencion)


@app.patch("/mantenciones/{id_mantencion}/reprogramar")
def reprogramar_mantencion_endpoint(id_mantencion: int, data: dict, request: Request):
    try:
        current_user = auth.obtener_usuario_desde_request(request)

        nueva_fecha = data.get("nueva_fecha")
        nueva_hora_inicio = data.get("nueva_hora_inicio")
        nueva_hora_fin = data.get("nueva_hora_fin")

        if not nueva_fecha or not nueva_hora_inicio or not nueva_hora_fin:
            raise HTTPException(
                status_code=400,
                detail="Se requieren nueva_fecha, nueva_hora_inicio y nueva_hora_fin",
            )

        mantenciones.reprogramar_mantencion(
            id_mantencion=id_mantencion,
            nueva_fecha=nueva_fecha,
            nueva_hora_inicio=nueva_hora_inicio,
            nueva_hora_fin=nueva_hora_fin,
            id_usuario=current_user["id_usuario"],
            rol=current_user["rol"],
            notas=data.get("notas"),
        )

        return {"status": "reprogramado", "id_mantencion": id_mantencion}

    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================
# Dispositivos
# ============================================================


@app.get("/dispositivos/")
def listar_dispositivos_endpoint(
    request: Request,
    tipo: str = Query(None, description="PC | Notebook"),
    area: str = Query(None),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    auth.obtener_payload(request)
    return dispositivos.listar_dispositivos(
        tipo=tipo, area=area, limit=limit, offset=offset
    )


@app.get("/dispositivos/{id_dispositivo}")
def obtener_dispositivo_endpoint(id_dispositivo: int, request: Request):
    auth.obtener_payload(request)
    dispositivo = dispositivos.obtener_dispositivo(id_dispositivo)
    if not dispositivo:
        raise HTTPException(status_code=404, detail="Dispositivo no encontrado")
    return dispositivo


def _validar_tipo_equipo(tipo_equipo):
    if not tipos_dispositivo.existe_tipo_activo(tipo_equipo):
        raise HTTPException(
            status_code=400,
            detail="Tipo de equipo inválido o inactivo en el catálogo",
        )


@app.post("/dispositivos/")
def crear_dispositivo_endpoint(data: dict, request: Request):
    try:
        current_user = auth.obtener_usuario_desde_request(request)
        if current_user["rol"] not in ("admin", "soporte"):
            raise HTTPException(status_code=403, detail="No autorizado")
        _validar_tipo_equipo(data.get("tipo_equipo"))
        id_dispositivo = dispositivos.crear_dispositivo(data)
        nombre = data.get("nombre_asignado") or data.get("nombre_equipo") or "sin nombre"
        eventos.registrar_evento(
            current_user["id_usuario"],
            "dispositivo_creado",
            id_dispositivo,
            f"Dispositivo creado: {nombre} ({data.get('tipo_equipo')})",
        )
        return {"id_dispositivo": id_dispositivo}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.patch("/dispositivos/{id_dispositivo}")
def actualizar_dispositivo_endpoint(id_dispositivo: int, data: dict, request: Request):
    try:
        current_user = auth.obtener_usuario_desde_request(request)
        if current_user["rol"] not in ("admin", "soporte"):
            raise HTTPException(status_code=403, detail="No autorizado")
        if "tipo_equipo" in data:
            _validar_tipo_equipo(data["tipo_equipo"])
        dispositivos.actualizar_dispositivo(id_dispositivo, data)
        campos = ", ".join(k for k in data.keys() if k in dispositivos.CAMPOS_EDITABLES)
        eventos.registrar_evento(
            current_user["id_usuario"],
            "dispositivo_editado",
            id_dispositivo,
            f"Campos actualizados: {campos}",
        )
        return {"status": "actualizado", "id_dispositivo": id_dispositivo}
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================
# Notificaciones
# ============================================================


@app.get("/notificaciones/")
def listar_notificaciones_endpoint(request: Request):
    payload = auth.obtener_payload(request)
    id_usuario = int(payload.get("sub"))
    return notif_repo.listar_notificaciones(id_usuario)


@app.get("/notificaciones/no-leidas")
def contar_no_leidas_endpoint(request: Request):
    payload = auth.obtener_payload(request)
    id_usuario = int(payload.get("sub"))
    return {"total": notif_repo.contar_no_leidas(id_usuario)}


@app.patch("/notificaciones/marcar-leidas")
def marcar_leidas_endpoint(request: Request, data: dict = {}):
    payload = auth.obtener_payload(request)
    id_usuario = int(payload.get("sub"))
    id_notificacion = data.get("id_notificacion")
    notif_repo.marcar_leidas(id_usuario, id_notificacion)
    return {"status": "ok"}

# ============================================================
# SLA
# ============================================================

# Listar tipos de SLA
@app.get("/sla-tipos-problema")
def listar_tipos_sla_endpoint(request: Request, solo_activos: bool = False):
    current_user = auth.obtener_usuario_desde_request(request)
    if current_user["rol"] not in ("admin", "soporte"):
        raise HTTPException(status_code=403, detail="No autorizado")
    return sla.listar_tipos_sla(solo_activos=solo_activos)


def _validar_tiempos_sla(tipo_problema, minimo, maximo):
    if not tipo_problema:
        raise HTTPException(status_code=400, detail="El tipo de problema es obligatorio")
    for valor in (minimo, maximo):
        if not isinstance(valor, int) or isinstance(valor, bool) or valor <= 0:
            raise HTTPException(
                status_code=400,
                detail="Los tiempos deben ser números enteros de horas mayores a 0",
            )
    if minimo > maximo:
        raise HTTPException(
            status_code=400, detail="El tiempo mínimo no puede superar al máximo"
        )


# Crear tipo de SLA
@app.post("/sla-tipos-problema")
def crear_tipo_sla_endpoint(data: dict, request: Request):
    current_user = auth.obtener_usuario_desde_request(request)
    if current_user["rol"] != "admin":
        raise HTTPException(status_code=403, detail="No autorizado")

    tipo_problema = str(data.get("tipo_problema") or "").strip()
    minimo = data.get("tiempo_minimo_horas")
    maximo = data.get("tiempo_maximo_horas")
    _validar_tiempos_sla(tipo_problema, minimo, maximo)

    try:
        id_sla_tipo = sla.crear_tipo_sla(tipo_problema, minimo, maximo)
    except mysql_errors.IntegrityError:
        raise HTTPException(status_code=409, detail="Ya existe ese tipo de problema")
    auditoria.registrar_accion(
        id_usuario_admin=current_user["id_usuario"],
        accion="crear_tipo_sla",
        entidad_tipo="sla_tipo",
        entidad_id=id_sla_tipo,
        detalle=f"Tipo SLA creado: {tipo_problema}",
    )
    return {"id_sla_tipo": id_sla_tipo}


# Editar tipo de SLA
@app.patch("/sla-tipos-problema/{id_sla_tipo}")
def editar_tipo_sla_endpoint(id_sla_tipo: int, data: dict, request: Request):
    current_user = auth.obtener_usuario_desde_request(request)
    if current_user["rol"] != "admin":
        raise HTTPException(status_code=403, detail="No autorizado")

    for campo in ("tiempo_minimo_horas", "tiempo_maximo_horas"):
        if campo in data and (
            not isinstance(data[campo], int) or isinstance(data[campo], bool) or data[campo] <= 0
        ):
            raise HTTPException(
                status_code=400,
                detail="Los tiempos deben ser números enteros de horas mayores a 0",
            )
    if "tipo_problema" in data and not str(data["tipo_problema"] or "").strip():
        raise HTTPException(status_code=400, detail="El tipo de problema es obligatorio")
    if "activo" in data and not isinstance(data["activo"], bool):
        raise HTTPException(status_code=400, detail="'activo' debe ser true/false")

    try:
        sla.editar_tipo_sla(id_sla_tipo, data)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except mysql_errors.IntegrityError:
        raise HTTPException(status_code=409, detail="Ya existe ese tipo de problema")

    auditoria.registrar_accion(
        id_usuario_admin=current_user["id_usuario"],
        accion="editar_tipo_sla",
        entidad_tipo="sla_tipo",
        entidad_id=id_sla_tipo,
        detalle=f"Campos editados: {', '.join(data.keys())}",
    )
    return {"status": "actualizado", "id_sla_tipo": id_sla_tipo}


# ============================================================
# Catálogo de tipos de dispositivo
# ============================================================

# Listar tipos de dispositivo (cualquier usuario autenticado: alimenta filtros y formularios)
@app.get("/tipos-dispositivo")
def listar_tipos_dispositivo_endpoint(request: Request, solo_activos: bool = False):
    auth.obtener_usuario_desde_request(request)
    return tipos_dispositivo.listar_tipos_dispositivo(solo_activos=solo_activos)


# Crear tipo de dispositivo
@app.post("/tipos-dispositivo")
def crear_tipo_dispositivo_endpoint(data: dict, request: Request):
    current_user = auth.obtener_usuario_desde_request(request)
    if current_user["rol"] != "admin":
        raise HTTPException(status_code=403, detail="No autorizado")

    nombre = str(data.get("nombre") or "").strip()
    if not nombre:
        raise HTTPException(status_code=400, detail="El nombre es obligatorio")

    try:
        id_tipo = tipos_dispositivo.crear_tipo_dispositivo(nombre)
    except mysql_errors.IntegrityError:
        raise HTTPException(status_code=409, detail="Ya existe ese tipo de dispositivo")

    auditoria.registrar_accion(
        id_usuario_admin=current_user["id_usuario"],
        accion="crear_tipo_dispositivo",
        entidad_tipo="tipo_dispositivo",
        entidad_id=id_tipo,
        detalle=f"Tipo de dispositivo creado: {nombre}",
    )
    return {"id_tipo_dispositivo": id_tipo}


# Editar tipo de dispositivo (nombre / activo)
@app.patch("/tipos-dispositivo/{id_tipo}")
def editar_tipo_dispositivo_endpoint(id_tipo: int, data: dict, request: Request):
    current_user = auth.obtener_usuario_desde_request(request)
    if current_user["rol"] != "admin":
        raise HTTPException(status_code=403, detail="No autorizado")

    if "nombre" in data:
        data["nombre"] = str(data["nombre"] or "").strip()
        if not data["nombre"]:
            raise HTTPException(status_code=400, detail="El nombre es obligatorio")
    if "activo" in data and not isinstance(data["activo"], bool):
        raise HTTPException(status_code=400, detail="'activo' debe ser true/false")

    try:
        tipos_dispositivo.editar_tipo_dispositivo(id_tipo, data)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except mysql_errors.IntegrityError:
        raise HTTPException(status_code=409, detail="Ya existe ese tipo de dispositivo")

    auditoria.registrar_accion(
        id_usuario_admin=current_user["id_usuario"],
        accion="editar_tipo_dispositivo",
        entidad_tipo="tipo_dispositivo",
        entidad_id=id_tipo,
        detalle=f"Campos editados: {', '.join(data.keys())}",
    )
    return {"status": "actualizado", "id_tipo_dispositivo": id_tipo}