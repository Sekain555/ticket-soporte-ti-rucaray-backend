# CONTEXTO — Sistema Tickets Rucaray (Backend)

## Stack tecnológico

| Tecnología | Versión | Rol |
|---|---|---|
| Python | 3.10+ | Lenguaje principal |
| FastAPI | Latest | Framework REST API |
| Uvicorn | Latest | Servidor ASGI |
| MySQL / MariaDB | Any | Base de datos relacional |
| mysql-connector-python | Latest | Driver de base de datos |
| PyJWT | Latest | Generación y validación de tokens JWT |
| bcrypt | Latest | Hash de contraseñas |
| python-dotenv | Latest | Variables de entorno desde `.env` |

**Versión actual:** `1.6.0`
**Compatibilidad frontend:** `1.6.0`

---

## Arquitectura

Patrón Repository con separación en capas:

```
main.py (API Gateway)
├── services/
│   ├── auth.py              → Lógica JWT y autenticación (expiración 8h)
│   └── sistemas.py          → Reconoce los tickets de los sistemas del asistente
└── repositories/
    ├── tickets.py            → CRUD tickets + auditoría automática + SLA
    ├── usuarios.py           → Gestión de usuarios
    ├── ticket_feed.py        → Registro de actividades de tickets
    ├── cambios_estado.py     → Historial de cambios de estado de tickets
    ├── mantenciones.py       → CRUD mantenciones + validación de conflictos
    ├── mantencion_feed.py    → Registro de actividades de mantenciones
    ├── dispositivos.py       → CRUD inventario de dispositivos informáticos
    ├── tipos_dispositivo.py  → Catálogo de tipos de dispositivo (alimenta tipo_equipo)
    ├── sla.py                → CRUD del catálogo sla_tipos_problema
    ├── auditoria.py          → Registro y lectura de acciones administrativas
    ├── eventos.py            → Historial de acciones por usuario (registro, catálogo y consulta)
    ├── notificaciones.py     → Notificaciones in-app
    └── menciones.py          → Menciones @ en comentarios
```

Toda operación de BD pasa por los repositories. `main.py` orquesta endpoints y delega lógica.

---

## Base de datos

**Nombre:** `sistema_tickets`

| Tabla | Descripción |
|---|---|
| `tickets` | Información principal de tickets |
| `usuarios` | Usuarios con contraseñas encriptadas |
| `ticket_feed` | Registro de actividades de tickets (comentarios, cambios) |
| `cambios_estado` | Historial de transiciones de estado de tickets |
| `sla_tipos_problema` | Tipos de problema con tiempos mínimos y máximos de resolución |
| `sla_cumplimiento` | Evaluación SLA por cada cierre de ticket |
| `mantenciones` | Agenda de mantenciones con estados y asignación de técnico |
| `mantencion_feed` | Registro de actividades de mantenciones |
| `dispositivos` | Inventario de dispositivos informáticos |
| `tipos_dispositivo` | Catálogo de tipos válidos de equipo (`nombre` único, `activo`). `dispositivos.tipo_equipo` sigue siendo VARCHAR y se valida contra este catálogo |
| `tokens_api_usos` | Consultas hechas con token: `id_token`, ruta, ticket, código de respuesta y fecha |
| `auditoria_admin` | Acciones administrativas: quién, qué acción, sobre qué entidad, detalle, cuándo |
| `auditoria_eventos` | Historial de acciones de cada usuario sobre tickets, dispositivos y mantenciones: `id_usuario`, `accion`, `entidad_tipo`, `entidad_id`, `detalle` (máx. 500 caracteres), `fecha`. Índices por (usuario, fecha) y (entidad) |
| `jornada_turnos` | Jornada única de STR: PK (`turno` dia/noche, `dia_semana`), `inicio`, `fin` (`HH:MM`). Sin filas de turno de día no hay jornada |
| `jornada_turno_noche` | Registro de cada activación o desactivación del turno de noche (`activo`, `fecha`, `id_usuario`) |
| `jornada_feriados` | Ajustes sobre los feriados del calendario: `agregar` (día no laborable propio) o `quitar` (feriado que se trabaja) |
| `horarios_disponibilidad` | Horario de disponibilidad semanal de cada usuario de soporte o admin: PK (`id_usuario`, `dia_semana` 0=lunes…6=domingo), `atiende`, `inicio_1`/`fin_1`, `inicio_2`/`fin_2` (dos franjas por día). Un usuario sin filas se considera siempre disponible |
| `notificaciones` | Notificaciones in-app por usuario |
| `tokens_api` | Tokens de solo lectura (servidor MCP): dueño, hash SHA-256, alcance, origen, creación, expiración, último uso y `activo` |
| `menciones` | Usuarios mencionados con @ en comentarios |

---

## Modelos principales

### Ticket
| Campo | Tipo | Notas |
|---|---|---|
| `id_ticket` | INT PK | Auto-incremental |
| `titulo` | VARCHAR | Obligatorio |
| `descripcion` | TEXT | Obligatorio |
| `tipo_problema` | VARCHAR(100) | Nombre descriptivo — debe coincidir con sla_tipos_problema.tipo_problema |
| `prioridad` | VARCHAR | Obligatorio |
| `dispositivo` | VARCHAR | Opcional |
| `estado` | ENUM | `abierto`, `en_progreso`, `resuelto`, `cerrado` |
| `id_usuario` | INT FK | Usuario que creó el ticket |
| `fecha_creacion` | DATETIME | |
| `tiempo_objetivo_horas` | INT | Horas máximas de resolución según SLA |
| `fecha_limite_resolucion` | DATETIME | Calculada al crear: `fecha_creacion + tiempo_objetivo_horas` |

### Usuario
| Campo | Tipo | Notas |
|---|---|---|
| `id_usuario` | INT PK | |
| `usuario` | VARCHAR | Username único |
| `contrasena` | VARCHAR | Hash bcrypt con salt único |
| `rol` | ENUM | `admin`, `soporte`, `usuario_rucaray`, `directivo` (consulta todo y participa en tickets, sin gestionar) (el rol de usuario final se llama `usuario_rucaray` en BD y API; en la UI se muestra como "usuario") |
| `nombre` | VARCHAR | |
| `apellido` | VARCHAR | |
| `departamento` | VARCHAR | |
| `puesto` | VARCHAR | |
| `activo` | TINYINT | 1 = activo, 0 = inhabilitado (soft delete). Un inhabilitado no puede iniciar sesión y su token deja de ser válido de inmediato |

### Mantención
| Campo | Tipo | Notas |
|---|---|---|
| `id_mantencion` | INT PK | Auto-incremental |
| `titulo` | VARCHAR | Obligatorio |
| `descripcion` | TEXT | Opcional |
| `id_usuario_solicitante` | INT FK | Usuario que creó la mantención |
| `id_usuario_asignado` | INT FK | Técnico asignado (opcional) |
| `fecha_propuesta` | DATE | |
| `hora_inicio` | TIME | |
| `hora_fin` | TIME | |
| `estado` | VARCHAR | `propuesto`, `confirmado`, `reprogramado`, `cancelado` |
| `notas_soporte` | TEXT | Opcional |
| `fecha_creacion` | DATETIME | |
| `fecha_actualizacion` | DATETIME | |

### Dispositivo
| Campo | Tipo | Notas |
|---|---|---|
| `id_dispositivo` | INT PK | Auto-incremental |
| `nombre_asignado` | VARCHAR | Persona o puesto asignado |
| `area` | VARCHAR | |
| `tipo_equipo` | VARCHAR | `PC`, `Notebook` |
| `marca` | VARCHAR | |
| `procesador` | VARCHAR | |
| `ram` | VARCHAR | |
| `disco_duro` | VARCHAR | |
| `monitor` | TINYINT | 0/1 |
| `antivirus` | TINYINT | 0/1 |
| `rj45` | TINYINT | 0/1 |
| `tipo_lan` | VARCHAR | DHCP / Estática |
| `direccion_ip` | VARCHAR | |
| `mac_wifi` | VARCHAR | |
| `version_windows` | VARCHAR | |
| `tipo_office` | VARCHAR | |
| `nombre_equipo` | VARCHAR | Hostname en red |
| `dominio` | TINYINT | 0/1 |
| `observaciones` | TEXT | |
| `fecha_registro` | DATETIME | |
| `fecha_actualizacion` | DATETIME | |

---

## Endpoints

### Autenticación y usuarios
| Método | Endpoint | Auth | Descripción |
|---|---|---|---|
| GET | `/` | ❌ | Estado de la API |
| GET | `/version` | ❌ | Versión actual |
| POST | `/login` | ❌ | Autenticación → retorna JWT |
| POST | `/usuarios` | ✅ admin | Crear usuario (valida rol, contraseña ≥ 6, duplicados → 409) |
| GET | `/usuarios` | ❌ | Listar usuarios activos (datos básicos). Con `incluir_inactivos=true` exige admin y devuelve todos con correo, departamento y `activo` |
| PATCH | `/usuarios/{id}` | ✅ admin | Editar nombre, apellido, correo, departamento, puesto, rol. No permite cambiar el propio rol |
| PATCH | `/usuarios/{id}/estado` | ✅ admin | Inhabilitar / reactivar. No permite inhabilitarse a sí mismo |
| PATCH | `/usuarios/{id}/password` | ✅ admin | Resetear contraseña (≥ 6 caracteres) |

### Tickets
| Método | Endpoint | Auth | Descripción |
|---|---|---|---|
| POST | `/tickets/` | ✅ | Crear ticket (asigna SLA automáticamente) |
| GET | `/tickets/` | ✅ | Listar tickets (filtrado por rol, estado y asignación; búsqueda, orden, paginación) |
| GET | `/tickets/{id}` | ✅ | Obtener ticket específico |
| PATCH | `/tickets/{id}` | ✅ | Editar campos del ticket (control por rol) |
| PATCH | `/tickets/{id}/estado` | ✅ admin/soporte | Actualizar estado + evaluación SLA (roles `usuario_rucaray` y `directivo` → 403) |
| PATCH | `/tickets/{id}/tipo-problema` | ✅ | Actualizar categoría + recalcular SLA |
| POST | `/tickets/{id}/feed` | ✅ | Agregar comentario al feed |
| GET | `/tickets/{id}/feed` | ✅ | Listar feed del ticket |
| GET | `/tickets/{id}/cambios-estado` | ✅ | Listar historial de estados |

### Administración y catálogos (solo admin, salvo lecturas indicadas)
| Método | Endpoint | Auth | Descripción |
|---|---|---|---|
| GET | `/auditoria` | ✅ admin | Lista cronológica de acciones administrativas (`limit`, `offset`) |
| GET | `/usuarios/{id}/historial` | ✅ el propio usuario o admin | Historial de acciones del usuario, del más reciente al más antiguo. Filtros `accion`, `entidad_tipo`, `desde`, `hasta` (AAAA-MM-DD, ambas incluidas), `limit` (1–100, def. 20), `offset`. Otro usuario → 403 |
| GET | `/historial/acciones` | ✅ cualquier rol | Catálogo de acciones con su etiqueta legible, para filtros y textos |
| GET | `/horario` | ✅ soporte o admin | Horario de disponibilidad propio (`null` si no lo configuró). Otros roles → 403 |
| PUT | `/horario` | ✅ soporte o admin | Guarda el horario propio: `dias` con los 7 días (`dia_semana`, `atiende`, `inicio_1`, `fin_1`, `inicio_2`, `fin_2` en `HH:MM`). Valida franjas; error → 400 |
| GET / PUT | `/jornada` | ✅ admin o directivo | Ver o guardar los turnos (`dia` y `noche`, 7 días cada uno) |
| PUT | `/jornada/turno-noche` | ✅ admin o directivo | Activa o desactiva el turno de noche (`activo`) |
| GET / POST | `/jornada/feriados` | ✅ admin o directivo | Lista por `anio`; agrega o restaura una fecha |
| DELETE | `/jornada/feriados/{fecha}` | ✅ admin o directivo | La fecha vuelve a ser laborable |
| GET | `/jornada/verificar` | ✅ | Indica si `fecha`, `hora_inicio`, `hora_fin` quedan fuera de jornada |
| DELETE | `/horario` | ✅ soporte o admin | Quita el horario propio (vuelve a considerarse siempre disponible) |
| GET | `/usuarios/{id}/disponibilidad` | ✅ cualquier rol | `{configurado, disponible, vuelve}` del usuario en este momento. `vuelve` = próxima franja (`AAAA-MM-DD HH:MM`) o `null` |
| GET | `/sla-tipos-problema` | ✅ admin/soporte | Listar tipos de SLA (`solo_activos`) |
| POST | `/sla-tipos-problema` | ✅ admin | Crear tipo (tiempos enteros > 0, mínimo ≤ máximo) |
| PATCH | `/sla-tipos-problema/{id}` | ✅ admin | Editar / activar / desactivar |
| GET | `/tipos-dispositivo` | ✅ cualquier rol | Listar catálogo (`solo_activos`) |
| POST | `/tipos-dispositivo` | ✅ admin | Crear tipo de dispositivo |
| PATCH | `/tipos-dispositivo/{id}` | ✅ admin | Renombrar (actualiza `dispositivos.tipo_equipo`) o activar/desactivar |

### Mantenciones
| Método | Endpoint | Auth | Descripción |
|---|---|---|---|
| POST | `/mantenciones/` | ✅ | Crear mantención (valida conflictos de horario) |
| GET | `/mantenciones/` | ✅ | Listar mantenciones (filtrado por rol) |
| GET | `/mantenciones/{id}` | ✅ | Obtener mantención específica |
| PATCH | `/mantenciones/{id}/estado` | ✅ | Actualizar estado (admin/soporte) |
| PATCH | `/mantenciones/{id}/reprogramar` | ✅ | Reprogramar fecha/hora (valida conflictos) |
| POST | `/mantenciones/{id}/feed` | ✅ | Agregar comentario al feed |
| GET | `/mantenciones/{id}/feed` | ✅ | Listar feed de la mantención |

### Dispositivos
| Método | Endpoint | Auth | Descripción |
|---|---|---|---|
| GET | `/dispositivos/` | ✅ | Listar dispositivos (filtro por tipo y área) |
| GET | `/dispositivos/{id}` | ✅ | Obtener dispositivo específico |
| POST | `/dispositivos/` | ✅ | Crear dispositivo (admin/soporte). `tipo_equipo` debe existir y estar activo en el catálogo |
| PATCH | `/dispositivos/{id}` | ✅ | Actualizar dispositivo (admin/soporte). Mismo criterio de `tipo_equipo` |

---

## Autenticación

- **Algoritmo:** JWT HS256
- **Expiración:** 8 horas
- **Payload del token:** `{ sub: id_usuario, usuario: username, rol: rol, exp: timestamp }`
- **Header requerido:** `Authorization: Bearer <token>`
- **Contraseñas:** bcrypt con salt único por usuario
- **Validación contra BD:** en cada request autenticado se consulta `usuarios.activo` y `usuarios.rol`; el rol efectivo es el de la BD, no el del token. Inhabilitar a un usuario o cambiarle el rol aplica de inmediato

---

### Token de solo lectura (servidor MCP)

- Se envía en el encabezado `X-API-Key` y actúa como su dueño, con el rol vigente en BD.
- Solo admite `GET`, `HEAD` y `OPTIONS`; cualquier otro método responde 403.
- `POST /tokens` emite (y anula el anterior) y `DELETE /tokens` revoca los propios. `GET /tokens`, `GET /tokens/{id}/usos` y `DELETE /tokens/{id}` los administran todos. Solo admin con sesión iniciada: con token responden 403.
- Cada llamada con token se registra en `tokens_api_usos`, también las rechazadas por token vencido o anulado; un token desconocido no se registra.
- Con 5 días o menos de vigencia (`DIAS_AVISO`), la respuesta lleva `X-Token-Dias-Restantes`.
- En las rutas de tickets solo alcanza los de los sistemas configurados: los que nombran en «Dispositivo afectado» alguno de `SISTEMAS_ASISTENTE` (palabra completa, sin distinguir mayúsculas ni tildes). Solución temporal en `services/sistemas.py` hasta que el inventario registre sistemas. El resto de las rutas de consulta no tiene este límite.
- Con token, `GET /tickets/` entrega por defecto los pendientes ordenados por fecha límite, y `GET /tickets/{id}` incluye `historial` y `cambios_estado`.

---

## Control de acceso por rol

| Rol | Tickets | Mantenciones | Dispositivos |
|---|---|---|---|
| `admin` | Todos + todas las operaciones | Todas + gestión | CRUD completo |
| `soporte` | Todos + todas las operaciones | Todas + gestión | CRUD completo |
| `usuario_rucaray` | Solo los propios (edición solo si abiertos) | Solo las propias | Solo lectura |
| `directivo` | Todos (crea; edita solo los propios abiertos) | Todas (crea las propias) | Solo lectura |

---

### Matriz de permisos por rol (fuente de verdad)

Toda card nueva debe **respetar esta matriz** en sus criterios de aceptación: la regla se aplica en el backend (la UI solo oculta controles) y cualquier cambio se refleja aquí en el mismo PR.

| Acción | admin | soporte | usuario (`usuario_rucaray`) | directivo |
|---|---|---|---|---|
| Crear ticket | ✅ | ✅ | ✅ | ✅ |
| Ver listado de tickets | Todos | Todos | Solo los propios | Todos |
| Editar ticket | Todos los campos (título, descripción, prioridad, dispositivo, tipo de problema) | Igual que admin | Solo título, descripción y dispositivo, **solo de sus tickets y solo si están abiertos** | Igual que usuario (solo los propios abiertos) |
| Cambiar estado (cerrar / reabrir / en progreso / resuelto) | ✅ | ✅ | ❌ | ❌ |
| Cambiar tipo de problema (recalcula SLA) | ✅ | ✅ | ❌ | ❌ |
| Asignar ticket | A cualquier admin/soporte | Solo a sí mismo | ❌ | ❌ (tampoco se le puede asignar desde la app) |
| Crear / ver mantenciones | ✅ todas | ✅ todas | Solo las propias | Ve todas, crea las propias; comenta solo en las propias |
| Cambiar estado / reprogramar mantención | ✅ | ✅ | ❌ | ❌ |
| Inventario de dispositivos | CRUD | CRUD | Solo lectura | Solo lectura |
| Catálogos (SLA, tipos de dispositivo) | CRUD | Solo lectura de SLA | ❌ | ❌ |
| Gestión de usuarios, auditoría | ✅ | ❌ | ❌ | ❌ |
| Jornada laboral, turno de noche y feriados | ✅ | ❌ | ❌ | ✅ |

El detalle, el feed y los cambios de estado de un ticket exigen sesión o token: admin, soporte y directivo ven todos; el resto, los propios y aquellos donde fue mencionado. El autor de un comentario sale de la sesión.

## Auditoría automática

**Jornada laboral (`repositories/jornada.py`):** una sola jornada para tickets y agenda. Cada turno tiene una franja por día; el de noche puede cruzar la medianoche y solo cuenta con el interruptor activo. Un feriado es una fecha del calendario y sus horas no cuentan en ningún turno (librería `holidays`, país `CL`). El plazo se fija al crear o reclasificar el ticket con el estado del interruptor en ese momento (`tickets.plazo_en_jornada = 1`); el tiempo real usa el registro de cambios del interruptor. Los cambios posteriores de turnos o feriados no mueven plazos ya fijados, pero sí afectan el tiempo real y el avance, que se calculan al consultar (`sla_porcentaje_usado`). Sin jornada configurada se calcula en horas corridas. Se usa la hora del servidor.

**Administrativa (`auditoria_admin`):** crear, editar, inhabilitar y reactivar usuarios, cambio de rol, reset de contraseña, y alta/edición de tipos de SLA y de dispositivo. Solo lectura vía `GET /auditoria`.

**Horario de disponibilidad (`horarios_disponibilidad`):** cada soporte o admin define su horario semanal (hasta dos franjas por día, que pueden terminar pasada la medianoche) y solo puede modificar el suyo. `repositories/horarios.py` calcula la disponibilidad al consultar con la hora del servidor; `GET /tickets/{id}` y `PATCH /tickets/{id}/asignar` devuelven `disponibilidad_asignado` (`null` si no hay técnico asignado). No se guarda nada en el ticket: si el técnico cambia su horario, la advertencia cambia sin tocarlo. Sin horario configurado no hay advertencia. No contempla feriados ni ausencias.

**Historial por usuario (`auditoria_eventos`):** registra quién hizo qué sobre tickets (crear, comentar, cambiar estado, editar, cambiar tipo de problema, asignar), dispositivos (crear, editar) y mantenciones (crear, comentar, cambiar estado, reprogramar). El catálogo de acciones vive en `repositories/eventos.py` (`ACCIONES`); una acción fuera del catálogo no se registra (los inicios de sesión no entran). `registrar_evento()` es de mejor esfuerzo: si falla, queda en el log y la acción del usuario no se ve afectada. Se consulta con `GET /usuarios/{id}/historial`.


**Tickets:**
- `ticket_feed` → log de toda actividad (creación, comentarios, cambios, ediciones)
- `cambios_estado` → historial de transiciones de estado
- `sla_cumplimiento` → resultado SLA al cerrar ticket

**Mantenciones:**
- `mantencion_feed` → log de toda actividad (creación, cambios de estado, reprogramación, comentarios)
- Registro automático en `crear_mantencion()`, `actualizar_estado_mantencion()` y `reprogramar_mantencion()`

---

## SLA por tipo de problema

Al crear un ticket:
1. Se detecta el `tipo_problema`
2. Se busca el tiempo máximo en `sla_tipos_problema`
3. Se asigna `tiempo_objetivo_horas` y se calcula `fecha_limite_resolucion`

Los tickets existentes no se modifican al cambiar la configuración de SLA.
Al editar el `tipo_problema` de un ticket existente, se recalcula el SLA automáticamente.

---

## Ciclo de vida del ticket
```
abierto → en_progreso → resuelto → cerrado
```
Las transiciones son bidireccionales.

## Ciclo de vida de la mantención
```
propuesto → confirmado → cancelado
         ↘ reprogramado ↗
```

---

## Serialización

Los campos `TIME` y `DATE` de MySQL retornan como `timedelta` y `date` de Python — se convierten a string en cada repository:
- `serializar_mantencion()` en `mantenciones.py`
- `serializar_dispositivo()` en `dispositivos.py`

---

## Configuración

### Variables de entorno (`.env`)
```
SECRET_KEY=...
SISTEMAS_ASISTENTE=STR,SIR,SCR,SISTEMA CALIDAD RUCARAY   # opcional; este es el valor por defecto
DB_HOST=...
DB_USER=...
DB_PASSWORD=...
DB_NAME=sistema_tickets
```

### CORS — Orígenes permitidos
```
http://localhost:8100
http://127.0.0.1:8100
http://192.168.4.195:8100
http://192.168.4.246:2000
```

### Ejecución
```bash
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

---

## Estado del roadmap

### DONE ✅
- Autenticación JWT + bcrypt
- CRUD tickets con auditoría completa
- Control de acceso por rol
- Filtro, paginación, ordenamiento y búsqueda de tickets
- Definición de SLA por tipo de problema (tabla sla_tipos_problema)
- Asignación automática de tiempo objetivo al crear ticket
- Evaluación de cumplimiento SLA al cerrar ticket (tabla sla_cumplimiento)
- Recálculo automático de SLA al cambiar categoría del ticket
- Edición de ticket con control por rol y auditoría en feed
- Validación de campos obligatorios al crear ticket (título, descripción, prioridad)
- Mostrar nombre del creador en listado de tickets (JOIN a usuarios)
- Modelo de datos para Agenda de Mantenciones
- Serialización de campos TIME y DATE en mantenciones
- Control de conflictos de horario en mantenciones (HTTP 409)
- Feed de actividades en mantenciones (registro automático + comentarios)
- Flujo de reprogramación con cambio de fecha/hora
- Base de datos para dispositivos informáticos (tabla + importación + CRUD)
- Expiración de token JWT a 8 horas
- Función de asignación de tickets con control por rol
- Notificaciones in-app (polling + BD + campana + badge + popover + sonido)
- Notificaciones por email (SMTP plantaloslirios.cl — tickets y mantenciones)
- Etiquetar usuarios en comentarios @ (menciones con modal, notificación y email diferenciado)
- Panel admin: crear, editar, inhabilitar/reactivar usuarios y resetear contraseña (`POST /usuarios` ya no está abierto)
- Catálogos administrables: tipos de SLA y tipos de dispositivo
- Auditoría administrativa con vista de solo lectura
- Restricción de acciones por rol aplicada en backend (cambio de estado y edición de tickets ajenos) + matriz de permisos documentada

### BACKLOG
- Mover CORS a variables de entorno
- Registro Histórico de Cumplimiento SLA
- Cálculo Automático del KPI de Resolución TI
- Exportación de Reporte KPI
- Reporte diario de trabajos
- Horarios de disponibilidad de soporte

---

## Pendientes técnicos conocidos

- `GET /usuarios` (listado básico) no requiere auth
- `ticket_feed.tipo` es un ENUM que no incluye `edicion` ni `cambio_categoria`: esos eventos se guardan con tipo vacío y solo se distinguen por el texto del detalle. El historial nuevo no depende de eso, pero el feed del ticket los muestra sin tipo
- El esquema de BD no está versionado en el repo: los cambios de tabla se aplican a mano (script SQL entregado con cada card)
- CORS hardcodeado en `main.py` — pendiente mover a `.env`

---

## Decisiones de arquitectura

| Decisión | Razón |
|---|---|
| Patrón Repository | Desacopla lógica de negocio del acceso a datos |
| Auditoría atómica en repository | Garantiza consistencia sin lógica duplicada |
| JWT stateless con expiración 8h | Sin almacenamiento de sesión; 8h = jornada laboral |
| bcrypt con salt único | Seguridad robusta de contraseñas |
| FastAPI separado del frontend | Escalabilidad, despliegue independiente |
| VARCHAR descriptivo en tipo_problema | Legibilidad directa en BD sin capa de traducción |
| tiempo_objetivo_horas en ticket | Preserva historial SLA aunque cambie configuración futura |
| Serialización en repository | Evita errores de tipo timedelta/date en respuestas JSON |
| Validación en FE y BE | FE es primera línea (UX); BE es última línea (seguridad) |
| Validar `activo` y `rol` contra BD en cada request | El JWT dura 8 h; sin esto, inhabilitar un usuario o bajarle el rol no tendría efecto hasta que expire |
| Catálogo de tipos de dispositivo sin FK | `dispositivos.tipo_equipo` sigue siendo VARCHAR (sin migración riesgosa de datos); se valida contra el catálogo al crear/editar y el renombre propaga el cambio |
| Soft delete de usuarios (`activo`) | Preserva el historial de tickets, feed y auditoría |
| `auditoria_eventos` como registro único, además de los feeds | Un solo lugar para consultar el historial de un usuario con filtros. Los feeds de ticket y mantención siguen siendo la línea de tiempo visible en cada detalle; el registro nuevo se escribe junto a ellos. `auditoria_admin` se mantiene aparte |
| Disponibilidad calculada al consultar, no guardada en el ticket | El horario cambia y una marca guardada quedaría desactualizada; la card «Horarios laborales» decidirá si hace falta una marca histórica |

### Integración MCP (lectura implementada)

El servidor vive en el repositorio `mcp-ticket` y se registra en Claude Code como `str` en el notebook del usuario; consulta esta API con el token de solo lectura.

| Decisión | Razón |
|---|---|
| El asistente se identifica con un token personal del usuario, primero de solo lectura | Actúa en nombre del usuario y ve lo mismo que él; la escritura queda para la última fase |
| Token aleatorio guardado como hash, con vencimiento de 30 días y revocable | Se anula al instante; poca exposición si alguien lo captura |
| Servidor MCP en Rust, con el SDK oficial `rmcp` | Se quiere explorar el lenguaje; el backend sigue en Python |
| Repositorio propio `mcp-ticket`, junto a backend y frontend | El código corre en el notebook del usuario, no en el servidor |
| Se entrega el ticket completo en texto: datos, personas, SLA y todo el historial | Los tickets no tienen adjuntos y su uso no ha mostrado información sensible |
| Conexión por HTTP en la red de la planta | HTTPS no está configurado; el token viaja sin cifrar, lo que se acota con vencimiento corto y solo lectura |
| Claude como asistente principal; modelo local como alternativa | No hay equipo suficiente para un modelo local capaz; el servidor MCP no depende de Claude para poder conectarlo después |

---

## Notas de desarrollo

- Rama principal de desarrollo: `dev`
- Rama de producción: `main`
- Flujo: `feature/nombre` → squash & merge a `dev`
- Credenciales y `.env` en `.gitignore`
- Deepwiki disponible en `deepwiki.com/Sekain555/[repo]`
