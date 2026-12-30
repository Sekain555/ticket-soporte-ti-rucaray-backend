# 📗 CHANGELOG — Backend (FastAPI / MySQL)

## [Unreleased]

### Added
- Cada consulta hecha con token queda registrada: dirección, ticket, fecha y resultado.
- El admin puede listar los tokens, ver sus consultas y anular uno (`GET /tokens`, `GET /tokens/{id}/usos`, `DELETE /tokens/{id}`).
- La respuesta avisa con `X-Token-Dias-Restantes` cuando al token le quedan 5 días o menos.

---

## [1.7.0] — 2026-12-30

### Added
- Token de acceso de solo lectura para el servidor MCP: vence a los 30 días, se envía en `X-API-Key` y lo emite o anula un admin (`POST /tokens`, `DELETE /tokens`).
- El listado de tickets filtra por asignación (`asignado=mi|sin_asignar`), por pendientes (`estado=pendientes`) y ordena por fecha límite.
- Con el token, el detalle de un ticket incluye su historial y sus cambios de estado.

### Security
- El detalle, el historial y los cambios de estado de un ticket exigen iniciar sesión, y cada persona ve solo los tickets que le corresponden.
- Los comentarios quedan a nombre de quien inició sesión.
- Se eliminó `POST /tickets/{id}/cambios-estado`.
- El token solo accede a tickets de los sistemas configurados (por «Dispositivo afectado»).

### Compatibility
- Probado con Frontend `1.8.1`.

---

## [1.6.0] — 2026-12-23

### Added
- Jornada laboral única, configurable por admin y directivo: turno de día, turno de noche con interruptor y feriados de Chile con ajustes manuales (`GET/PUT /jornada`, `PUT /jornada/turno-noche`, `GET/POST/DELETE /jornada/feriados`).
- Aviso de mantención fuera de jornada (`GET /jornada/verificar`).
- El horario personal de disponibilidad admite franjas que terminan pasada la medianoche.
- Rol `directivo`: ve todos los tickets, mantenciones y dispositivos, crea tickets y mantenciones propios y comenta en cualquier ticket, sin poder gestionar ni administrar.
- Horario de disponibilidad para soporte y admin: cada persona define el suyo (hasta dos franjas por día) y el detalle del ticket y la asignación informan si el técnico asignado está fuera de su horario y cuándo vuelve (`GET/PUT/DELETE /horario`, `GET /usuarios/{id}/disponibilidad`).
- Historial de acciones por usuario: cada usuario puede consultar el suyo y el admin el de cualquiera, con paginación y filtros por acción, tipo de entidad y fechas (`GET /usuarios/{id}/historial`, `GET /historial/acciones`).
- Registro de acciones sobre tickets (crear, comentar, cambiar estado, editar, cambiar tipo de problema, asignar), dispositivos (crear, editar) y mantenciones (crear, comentar, cambiar estado, reprogramar).
- Gestión de usuarios para administradores: editar datos y rol, inhabilitar/reactivar y resetear contraseña (`PATCH /usuarios/{id}`, `/estado`, `/password`).
- Catálogo administrable de tipos de problema SLA (`GET/POST/PATCH /sla-tipos-problema`).
- Catálogo administrable de tipos de dispositivo (`GET/POST/PATCH /tipos-dispositivo`); el tipo de equipo de un dispositivo se valida contra el catálogo.
- Registro de auditoría de acciones administrativas con consulta cronológica (`GET /auditoria`).
- `GET /usuarios?incluir_inactivos=true` (solo admin) con correo, departamento y estado.
- Matriz de permisos por rol documentada en `CONTEXTO.md`.

### Changed
- Con la jornada configurada, el plazo, el tiempo real y el cumplimiento del SLA de los tickets nuevos cuentan solo horas laborables. Los anteriores conservan su plazo.
- Editar un ticket sin cambiar su tipo de problema ya no recalcula el plazo.
- `POST /usuarios` ahora exige sesión de administrador (antes estaba abierto) y valida rol, contraseña y duplicados.
- Un usuario inhabilitado no puede iniciar sesión y pierde el acceso de inmediato aunque su sesión siga vigente; los cambios de rol también aplican al instante.
- El listado de usuarios por defecto solo incluye usuarios activos, por lo que los inhabilitados dejan de aparecer como técnicos asignables.

### Fixed
- Un usuario sin permiso ya no puede cambiar el estado (cerrar/reabrir) de un ticket: la API responde 403.
- Un usuario ya no puede editar tickets de otros usuarios.

### Compatibility
- Probado con Frontend `1.7.0`.

### Notes
- Release **Administración**.
- Requiere script SQL previo al despliegue (usuarios, auditoría, tipos de dispositivo, historial de acciones, horario de disponibilidad, rol directivo y jornada laboral) y `pip install -r requirements.txt`.
- Cierra las cards "Funciones completas para admin" y "Restringir acciones de ticket por usuario".

---

## [1.5.0] — 2026-07-08

### Added
- Campo `id_asignado` en tabla `tickets` como FK a `usuarios`.
- Función `asignar_ticket()` en `tickets.py` con control por rol y registro en feed.
- Endpoint `PATCH /tickets/{id_ticket}/asignar`.
- `obtener_ticket()` actualizado con LEFT JOIN para retornar `nombre_asignado` y `apellido_asignado`.
- Tabla `notificaciones` con campos `id_notificacion`, `id_usuario`, `tipo`, `mensaje`, `leida`, `referencia_id`, `referencia_tipo`, `fecha`.
- Repository `notificaciones.py` con funciones `crear_notificacion()`, `notificar_usuarios()`, `listar_notificaciones()`, `contar_no_leidas()` y `marcar_leidas()`.
- Endpoints `GET /notificaciones/`, `GET /notificaciones/no-leidas`, `PATCH /notificaciones/marcar-leidas`.
- Integración de notificaciones in-app en `tickets.py`, `mantenciones.py`, `ticket_feed.py` y `mantencion_feed.py`.
- `services/email.py` con funciones `enviar_email()` y `enviar_email_multiples()` — SMTP `plantaloslirios.cl`.
- `templates/email_templates.py` con templates HTML para todos los eventos.
- Integración de emails en creación/asignación/cierre de tickets, comentarios de feed, creación/confirmación/cancelación/reprogramación de mantenciones y comentarios de mantenciones.
- Tabla `menciones` con campos `id_mencion`, `id_usuario`, `referencia_id`, `referencia_tipo`, `id_feed`, `fecha`.
- Repository `menciones.py` con funciones `registrar_mencion()`, `registrar_menciones()`, `obtener_mencionados()` y `es_mencionado()`.
- Detección de menciones `@NombreApellido` en `ticket_feed.py` y `mantencion_feed.py` via regex con búsqueda por `CONCAT(nombre, apellido)`.
- Notificación y email diferenciados para usuarios mencionados vs destinatarios normales.
- Campo `puesto` agregado al SELECT de `listar_usuarios()`.
- Filtro `rol=tecnicos` en `listar_usuarios()` para obtener admin+soporte simultáneamente.

### Compatibility
- Probado con Frontend `1.6.0`.

### Notes
- Release completo de la **Sección 3 — Asignación y Colaboración**.
- Variables SMTP en `.env` — nunca en el repositorio.
- `BASE_URL` en `email_templates.py` pendiente mover a `.env`.
- Notificaciones email para SLA vencido/próximo a vencer pospuestas — anotadas en IDEAS Y FEATURES.

---

## [1.4.0] — 2026-06-18

### Added
- Función `editar_ticket()` en `tickets.py` con control de acceso por rol — admin/soporte editan título, descripción, prioridad, dispositivo y tipo de problema; usuarios solo editan título, descripción y dispositivo en tickets abiertos.
- Endpoint `PATCH /tickets/{id_ticket}` para edición general de campos del ticket.
- Registro automático en feed con detalle de cada campo modificado (valor anterior → nuevo).
- Recálculo automático de SLA al cambiar tipo de problema desde edición.
- Parámetro `search` en `GET /tickets/` — búsqueda con `LIKE` en título, descripción e ID.
- JOIN a tabla `usuarios` en `listar_tickets()` — retorna `nombre_usuario` y `apellido_usuario` en el listado.
- Validación de campos obligatorios en `crear_ticket()` — título, descripción y prioridad con `ValueError` → HTTP 400.

### Compatibility
- Probado con Frontend `1.5.0`.

### Notes
- Release completo de la **Sección 2 — Gestión y Búsqueda de Tickets**.
- El endpoint `PATCH /tickets/{id_ticket}` debe ir después de los endpoints específicos (`/estado`, `/tipo-problema`) en `main.py` para evitar conflictos de routing.

---

## [1.3.0] — 2026-05-04

### Added
- Tabla `dispositivos` con 19 campos: `nombre_asignado`, `area`, `tipo_equipo`, `marca`, `procesador`, `ram`, `disco_duro`, `monitor`, `antivirus`, `rj45`, `tipo_lan`, `direccion_ip`, `mac_wifi`, `version_windows`, `tipo_office`, `nombre_equipo`, `dominio`, `observaciones`, `fecha_registro`, `fecha_actualizacion`.
- Repository `dispositivos.py` con funciones `listar_dispositivos()` (filtros por tipo y área), `obtener_dispositivo()`, `crear_dispositivo()` y `actualizar_dispositivo()`.
- Función `serializar_dispositivo()` que convierte campos `datetime` a string antes de retornar.
- Endpoints REST: `GET /dispositivos/`, `GET /dispositivos/{id}`, `POST /dispositivos/`, `PATCH /dispositivos/{id}`.
- Control de acceso por rol en creación y edición — solo `admin` y `soporte`.
- 63 registros iniciales importados desde Excel de inventario Rucaray (PCs y Notebooks).

### Compatibility
- Probado con Frontend `1.3.0`.

### Notes
- Release completo del grupo funcional **Inventario de Dispositivos** (MVP).
- Campos excluidos intencionalmente en esta versión: Anydesk, claves de equipo, fecha de mantención — pendientes de aprobación.
- La siguiente iteración del módulo (`En dispositivos considerar programas y sistemas`) queda en backlog.

---

## [1.2.0] — 2026-04-27

### Added
- Tabla `mantenciones` con campos `titulo`, `descripcion`, `id_usuario_solicitante`, `id_usuario_asignado`, `fecha_propuesta`, `hora_inicio`, `hora_fin`, `estado`, `notas_soporte`, `fecha_creacion`, `fecha_actualizacion`.
- Tabla `mantencion_feed` para registro de actividades de cada mantención (`creacion`, `cambio_estado`, `reprogramacion`, `comentario`), con referencia a usuario y fecha.
- Endpoints REST completos para mantenciones: `POST /mantenciones/`, `GET /mantenciones/`, `GET /mantenciones/{id}`, `PATCH /mantenciones/{id}/estado`, `PATCH /mantenciones/{id}/reprogramar`.
- Endpoints de feed: `POST /mantenciones/{id}/feed`, `GET /mantenciones/{id}/feed`.
- Validación de conflictos de horario al crear una mantención — retorna HTTP 409 con mensaje descriptivo que identifica la mantención en conflicto. Mantenciones canceladas no bloquean horarios.
- Validación de conflictos de horario al reprogramar, excluyendo la mantención actual.
- Registro automático en feed al crear (`Mantención agendada`), al cambiar estado (estado anterior → nuevo + notas) y al reprogramar (fecha/hora anterior → nueva + notas).
- Función `serializar_mantencion()` que convierte campos `TIME` y `DATE` de MySQL (`timedelta`, `date`) a string antes de retornar.
- Control de acceso por rol en todos los endpoints de mantenciones — admin/soporte ven todas, usuario solo las propias.
- Repository `mantencion_feed.py` con funciones `agregar_evento()` y `listar_feed()`.

### Changed
- `actualizar_estado_mantencion()` ahora obtiene el estado anterior antes de actualizar para registrarlo correctamente en el feed.

### Compatibility
- Probado con Frontend `1.2.0`.

### Notes
- Release completo del grupo funcional **Agenda de Mantenciones**.
- La acción "Reprogramar" cambia el estado a `reprogramado` automáticamente.
- Los estados válidos de mantención son: `propuesto`, `confirmado`, `reprogramado`, `cancelado`.

---

## [1.1.0] — 2026-03-24

### Added
- Tabla `sla_tipos_problema` con 13 tipos de problema y sus tiempos mínimos y máximos de resolución en horas.
- Columnas `tiempo_objetivo_horas` y `fecha_limite_resolucion` en tabla `tickets`, calculadas automáticamente al crear el ticket según el tipo de problema.
- Tabla `sla_cumplimiento` para registrar el resultado SLA de cada cierre de ticket (`dentro_plazo`, `fuera_plazo`, `sin_sla`), con `fecha_cierre`, `fecha_limite` y `tiempo_real_horas`.
- Endpoint `PATCH /tickets/{id}/tipo-problema` para actualizar la categoría del ticket desde el detalle, con recálculo automático de `tiempo_objetivo_horas` y `fecha_limite_resolucion`.
- Evaluación automática de cumplimiento SLA al cerrar un ticket — resultado retornado en la respuesta del endpoint `PATCH /tickets/{id}/estado`.
- `obtener_ticket()` ahora retorna `sla_tiempo_minimo_horas` mediante LEFT JOIN con `sla_tipos_problema`.

### Changed
- `tipo_problema` en tabla `tickets` migrado de ENUM de códigos cortos a VARCHAR(100) con nombres descriptivos.
- `actualizar_tipo_problema_ticket()` ahora recalcula `tiempo_objetivo_horas` y `fecha_limite_resolucion` al cambiar la categoría, usando `fecha_creacion` como base.
- `actualizar_estado_ticket()` ahora retorna `resultado_sla` al cerrar — `None` en cualquier otro cambio de estado.

### Compatibility
- Probado con Frontend `1.1.0`.

### Notes
- Release completo del grupo funcional **Implementación de SLA**.
- La tabla `sla_cumplimiento` está diseñada para alimentar reportes KPI en versiones futuras.
- El umbral de evaluación SLA usa `fecha_limite_resolucion` calculada al momento de creación del ticket, preservando el valor histórico aunque cambie la configuración SLA posterior.

---

## [1.0.0] — 2026-02-15

### Added
- Implementación formal de control de acceso basado en roles (RBAC) mediante decorator `role_required` en endpoints protegidos.

### Changed
- Limpieza y simplificación del manejo de expiración de tokens JWT.
- Refuerzo en validación de permisos por endpoint.

### Compatibility
- Probado con Frontend `1.0.0`.
- Contrato API mantiene versión `/api/v1`.

### Notes
- Primer release estable en producción.
- Se promueven a estable funcionalidades validadas en versiones beta previas.

---

## [0.9.0-beta.1] — 2025-10-20

### Added
- Filtro de tickets por estado (`abiertos`, `cerrados`, `todos`) mediante parámetro `status`.
- Soporte de paginación en endpoint `/tickets` con parámetros `limit` y `offset`.

### Changed
- Estructura de respuesta actualizada: inclusión de `total`, `limit` y `offset`.
- Mejoras en validaciones de parámetros y manejo de errores.
- Revisión de serialización para campos opcionales.

### Fixed
- Correcciones menores en control de errores y formatos de respuesta JSON.

### Compatibility
- Probado con Frontend `0.10.0-rc.1`.
- Contrato API mantiene compatibilidad con `/api/v1`.

### Notes
- Release beta desplegado para pruebas internas del sistema de soporte TI.
- Versión enfocada en optimización de consultas y control de respuesta.

---

## [0.8.0-beta.1] — 2025-09-28

### Added
- Endpoints principales: `/usuarios`, `/tickets`, `/login`, `/version`.
- CRUD completo de tickets (crear, listar, actualizar, cerrar).
- Autenticación JWT y manejo de roles (`admin`, `soporte`, `usuario_rucaray`).
- Integración inicial con base de datos MySQL/MariaDB.
- Middleware de auditoría para registro de acciones de usuario.

### Changed
- Validaciones de entrada y manejo de errores centralizado.
- Estructura inicial de respuesta JSON unificada.

### Notes
- Primer release beta funcional, base para pruebas de integración con frontend.
- Desplegado en entorno interno (departamentos de informática y estadística).

---

## 📊 Compatibility Matrix

| Frontend | Backend | Estado | Fecha | Notas |
|---|---|---|---|---|
| 1.7.0 | 1.6.0 | ✅ Compatible | 2026-12-23 | Release Administración |
| 1.6.0 | 1.5.0 | ✅ Compatible | 2026-07-08 | Release Asignación y Colaboración |
| 1.5.0 | 1.4.0 | ✅ Compatible | 2026-06-18 | Release Gestión y Búsqueda |
| 1.4.0 | 1.3.0 | ✅ Compatible | 2026-05-10 | Release Mejoras UX y Flujo |
| 1.3.0 | 1.3.0 | ✅ Compatible | 2026-04-29 | Release MVP Inventario de Dispositivos |
| 1.2.0 | 1.2.0 | ✅ Compatible | 2026-04-27 | Release grupo Agenda de Mantenciones |
| 1.1.0 | 1.1.0 | ✅ Compatible | 2026-03-24 | Release grupo SLA |
| 1.0.0 | 1.0.0 | ✅ Compatible | 2026-02-15 | Primera versión estable en producción |
| 0.10.0-rc.1 | 0.9.0-beta.1 | ✅ Compatible | 2025-10-20 | Release conjunto en entorno de pruebas |
| 0.9.0-rc.1 | 0.8.0-beta.1 | ✅ Compatible | 2025-09-28 | Versión inicial integrada |