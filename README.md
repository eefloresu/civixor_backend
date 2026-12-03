# Backend de Civixor

API con FastAPI y PostgreSQL. Esta primera entrega cubre registro, inicio de sesión, alta de obras, personal, asignaciones y asistencia.

## Ejecutar en macOS

1. Crea una base de desarrollo llamada `civixor` en PostgreSQL. En DBeaver, abre una conexión a esa base y ejecuta `civixor_postgresql.sql` completo una vez. Si el esquema `civixor` ya existe, reutiliza esa base.
2. En la terminal, desde la carpeta del proyecto, ejecuta:

   ```bash
   cd backend
   python3.13 -m venv .venv
   source .venv/bin/activate
   python -m pip install -r requirements.txt
   cp .env.example .env
   python -c 'import secrets; print(secrets.token_urlsafe(48))'
   ```

3. Edita `backend/.env`. En `DATABASE_URL` usa el mismo servidor, usuario y base que en DBeaver. Si tu conexión local funciona sin especificar usuario, normalmente PostgreSQL usa tu usuario de macOS. Puedes probar `DATABASE_URL=postgresql:///civixor` para una conexión local por socket. En `JWT_SECRET` pega el valor generado en el paso anterior.
4. Arranca el servidor y abre [Swagger UI](http://127.0.0.1:8000/docs).

   ```bash
   python -m uvicorn app.main:app --reload --env-file .env
   ```

## Probar el flujo en Swagger

Las rutas usan el prefijo `/api/v1`, salvo `/salud`.

| Paso | Ruta | Datos de ejemplo |
| --- | --- | --- |
| 1 | `POST /auth/registro` | `{"nombre_completo":"Ana López","empresa":"Constructora de prueba","correo":"ana@example.com","contrasena":"MiClaveDePrueba2026","acepta_terminos":true}` |
| 2 | `POST /auth/login` | Envía el mismo correo y contraseña. Copia el valor de `access_token`, pulsa **Authorize** y pega el token. |
| 3 | `POST /proyectos` | `{"nombre":"Casa Rivera","cliente":"Familia Rivera","ubicacion":"Tegucigalpa","tipo_obra":"Residencial","presupuesto":"285000.00","fecha_inicio":"2026-11-01","fecha_entrega_estimada":"2026-12-12"}` |
| 4 | `POST /personal` | `{"nombre_completo":"Luis García","cargo":"Electricista"}` |
| 5 | `PUT /personal/{personal_id}/obras/{proyecto_id}` | Usa los ID que devolvieron los pasos 3 y 4. |
| 6 | `GET /proyectos/{proyecto_id}/asistencia/lista` | Indica `fecha=2026-11-26`. Luis aparece como `sin_registrar`. |
| 7 | `PUT /proyectos/{proyecto_id}/asistencia/{fecha}/{personal_id}` | Para la misma fecha, envía `{"estado":"presente","entrada":"2026-11-26T07:00:00-06:00","salida":"2026-11-26T16:00:00-06:00"}`. |
| 8 | `GET /proyectos/{proyecto_id}/asistencia/historial` | Consulta con `desde=2026-11-01` y `hasta=2026-11-30`. |

## Reglas de esta primera entrega

- El registro crea una empresa y su cuenta administradora en una sola transacción. Las contraseñas se almacenan con Argon2. Cada solicitud autenticada obtiene la empresa y el rol desde PostgreSQL.
- Administradores y gerentes dan de alta proyectos y personal, asignan personas y gestionan asistencia. Un residente puede gestionar asistencia en las obras donde es responsable o tiene una asignación activa. El flujo inicial de registro crea cuentas administradoras.
- El `PUT` de asistencia guarda o reemplaza la marca completa del día. Para agregar la salida, vuelve a enviar el estado y la entrada junto con la salida. La jornada usa la fecha local de Honduras, admite una salida al día siguiente y calcula la duración transcurrida entre las dos horas. La duración incluye cualquier descanso dentro de ese intervalo.
- La lista para pasar asistencia usa las asignaciones activas actuales e incluye las marcas que ya existan para esa fecha. El historial muestra las marcas guardadas.

## Rutas de la versión 0.2

Usa el prefijo `/api/v1`. En Swagger, inicia sesión y autoriza el token. El catálogo de planes es público. Las demás rutas nuevas requieren autenticación.

| Módulo | Rutas |
| --- | --- |
| Obras | `GET/PUT /proyectos/{proyecto_id}`, `GET/POST /proyectos/{proyecto_id}/etapas`, `GET /proyectos/{proyecto_id}/avances`, `POST /proyectos/{proyecto_id}/etapas/{etapa_id}/avances` |
| Personal | `PUT /personal/{personal_id}`, `GET /personal/{personal_id}/obras`, `DELETE /personal/{personal_id}/obras/{proyecto_id}` |
| Accesos | `GET /usuarios`, `POST /usuarios/personal/{personal_id}`, `DELETE /usuarios/{usuario_id}` |
| Compras | `GET/POST /proveedores`, `PUT /proveedores/{proveedor_id}`, `GET/POST /gastos`, `GET /pagos`, `POST /gastos/{gasto_id}/pagos` |
| Inventario | `GET/POST /materiales`, `GET /inventarios`, `PUT /proyectos/{proyecto_id}/inventarios/{material_id}`, `GET/POST /proyectos/{proyecto_id}/inventarios/{material_id}/movimientos` |
| Evidencias | `GET/POST /proyectos/{proyecto_id}/evidencias`, `GET /proyectos/{proyecto_id}/evidencias/{evidencia_id}/archivo` |
| Actividad y reportes | `GET /actividad`, `PUT /proyectos/{proyecto_id}/metas/{mes}`, `GET /reportes/presupuesto-mensual`, `GET /reportes/presupuesto-mensual.csv`, `GET /reportes/gastos-por-rubro` |
| Empresa y plan | `GET /empresa`, `GET /planes` |

- `POST /proyectos` acepta un responsable y etapas opcionales. `PUT /proyectos/{proyecto_id}` recibe el formulario completo e incluye el estado de la obra.
- El administrador puede habilitar acceso a una persona existente con correo, contraseña y rol. Eliminar un acceso lo desactiva. Desasignar una persona conserva sus marcas de asistencia.
- Para probar materiales, crea primero el material y configura su inventario en una obra. Registra una entrada antes de una salida. Para pagos, registra un gasto y usa su ID. El pago puede ser parcial.
- Para subir evidencia envía el archivo como cuerpo binario con `Content-Type` de JPG, PNG o PDF y los parámetros `etapa_id` y `nombre_archivo` en la URL. Puedes asociar un `avance_id` y agregar una `descripcion`. El límite es 10 MiB por archivo. Configura `EVIDENCIAS_DIR` si necesitas una ruta persistente distinta de `archivos_evidencias/`.
- Indica los meses de metas y presupuesto con el primer día, por ejemplo `2026-11-01`. Los reportes comparan metas registradas con gastos y ofrecen exportación mensual CSV.
- Esta versión usa el esquema PostgreSQL existente. La contratación de planes, la aplicación de sus límites, la exportación PDF/Excel y las pantallas React de los módulos nuevos quedan pendientes.
