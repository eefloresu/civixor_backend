-- Civixor | Esquema inicial para ejecutar una vez en una base PostgreSQL.
-- Importes en lempiras. El backend valida permisos y filtra por empresa.
-- La confirmación de contraseña se valida en la aplicación. Se guarda el hash.
BEGIN;
CREATE SCHEMA civixor;
SET LOCAL search_path TO civixor, public;

CREATE TABLE planes (
    codigo text PRIMARY KEY,
    nombre text NOT NULL,
    precio_mensual numeric(14,2) NOT NULL CHECK (precio_mensual >= 0),
    limite_proyectos integer CHECK (limite_proyectos > 0),
    limite_usuarios integer CHECK (limite_usuarios > 0)
);
INSERT INTO planes VALUES
    ('basico', 'Básico', 500, 3, 5),
    ('profesional', 'Profesional', 1000, 15, 20),
    ('empresarial', 'Empresarial', 2000, NULL, NULL);

CREATE TABLE empresas (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre text NOT NULL,
    ubicacion text
);

CREATE TABLE suscripciones (
    empresa_id bigint PRIMARY KEY REFERENCES empresas,
    plan_codigo text NOT NULL REFERENCES planes,
    ciclo text NOT NULL CHECK (ciclo IN ('mensual', 'anual')),
    precio_contratado numeric(14,2) NOT NULL CHECK (precio_contratado >= 0),
    fecha_renovacion date NOT NULL
);

CREATE TABLE personal (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    empresa_id bigint NOT NULL REFERENCES empresas,
    nombre_completo text NOT NULL,
    cargo text NOT NULL,
    correo text,
    telefono text,
    activo boolean NOT NULL DEFAULT true,
    UNIQUE (empresa_id, id)
);

CREATE TABLE usuarios (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    empresa_id bigint NOT NULL,
    personal_id bigint NOT NULL UNIQUE,
    correo_acceso text NOT NULL,
    contrasena_hash text NOT NULL,
    rol text NOT NULL CHECK (rol IN ('administrador', 'gerente', 'residente', 'finanzas', 'colaborador')),
    activo boolean NOT NULL DEFAULT true,
    terminos_aceptados_en timestamptz,
    UNIQUE (empresa_id, id),
    FOREIGN KEY (empresa_id, personal_id) REFERENCES personal (empresa_id, id)
);
CREATE UNIQUE INDEX usuarios_correo_acceso_idx ON usuarios (lower(correo_acceso));

CREATE TABLE proyectos (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    empresa_id bigint NOT NULL REFERENCES empresas,
    responsable_id bigint,
    nombre text NOT NULL,
    cliente text NOT NULL,
    ubicacion text NOT NULL,
    tipo_obra text NOT NULL,
    descripcion text,
    presupuesto numeric(14,2) NOT NULL CHECK (presupuesto >= 0),
    fecha_inicio date NOT NULL,
    fecha_entrega_estimada date NOT NULL CHECK (fecha_entrega_estimada >= fecha_inicio),
    estado text NOT NULL DEFAULT 'planificado'
        CHECK (estado IN ('planificado', 'en_curso', 'pausado', 'finalizado', 'cancelado')),
    UNIQUE (empresa_id, id),
    FOREIGN KEY (empresa_id, responsable_id) REFERENCES personal (empresa_id, id)
);

-- Una asignación identifica a una persona en una obra. Puede haber varias obras por persona.
CREATE TABLE asignaciones_personal (
    empresa_id bigint NOT NULL,
    proyecto_id bigint NOT NULL,
    personal_id bigint NOT NULL,
    activa boolean NOT NULL DEFAULT true,
    asignado_en timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (empresa_id, proyecto_id, personal_id),
    FOREIGN KEY (empresa_id, proyecto_id) REFERENCES proyectos (empresa_id, id),
    FOREIGN KEY (empresa_id, personal_id) REFERENCES personal (empresa_id, id)
);
CREATE INDEX asignaciones_por_persona_idx ON asignaciones_personal (empresa_id, personal_id);

-- Fecha de la jornada en Honduras. La salida puede ocurrir al día siguiente.
CREATE TABLE asistencias (
    empresa_id bigint NOT NULL,
    proyecto_id bigint NOT NULL,
    personal_id bigint NOT NULL,
    fecha date NOT NULL,
    estado text NOT NULL CHECK (estado IN ('presente', 'tarde', 'ausente', 'justificado')),
    entrada timestamptz,
    salida timestamptz,
    observacion text,
    registrado_por bigint NOT NULL,
    registrado_en timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (empresa_id, proyecto_id, personal_id, fecha),
    FOREIGN KEY (empresa_id, proyecto_id, personal_id)
        REFERENCES asignaciones_personal (empresa_id, proyecto_id, personal_id),
    FOREIGN KEY (empresa_id, registrado_por) REFERENCES usuarios (empresa_id, id),
    CHECK (
        (estado IN ('presente', 'tarde') AND entrada IS NOT NULL)
        OR (estado IN ('ausente', 'justificado') AND entrada IS NULL AND salida IS NULL)
    ),
    CHECK (entrada IS NULL OR (entrada AT TIME ZONE 'America/Tegucigalpa')::date = fecha),
    CHECK (salida IS NULL OR salida > entrada),
    CHECK (estado <> 'justificado' OR nullif(btrim(observacion), '') IS NOT NULL)
);
CREATE INDEX asistencias_por_obra_fecha_idx ON asistencias (empresa_id, proyecto_id, fecha);
CREATE INDEX asistencias_por_persona_fecha_idx ON asistencias (empresa_id, personal_id, fecha);

CREATE VIEW v_asistencias AS
SELECT a.*, p.nombre_completo AS persona, o.nombre AS obra,
       a.entrada AT TIME ZONE 'America/Tegucigalpa' AS entrada_local,
       a.salida AT TIME ZONE 'America/Tegucigalpa' AS salida_local,
       a.salida - a.entrada AS duracion_jornada
FROM asistencias a
JOIN personal p ON (p.empresa_id, p.id) = (a.empresa_id, a.personal_id)
JOIN proyectos o ON (o.empresa_id, o.id) = (a.empresa_id, a.proyecto_id);

CREATE VIEW v_personal AS
SELECT p.*, u.rol AS acceso,
       CASE WHEN EXISTS (
           SELECT 1 FROM asignaciones_personal a
           JOIN proyectos pr ON (pr.empresa_id, pr.id) = (a.empresa_id, a.proyecto_id)
           WHERE a.empresa_id = p.empresa_id AND a.personal_id = p.id AND a.activa
             AND pr.estado NOT IN ('finalizado', 'cancelado')
       ) THEN 'asignado' ELSE 'disponible' END AS estado_asignacion
FROM personal p
LEFT JOIN usuarios u ON u.empresa_id = p.empresa_id AND u.personal_id = p.id AND u.activo;

CREATE TABLE etapas (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    empresa_id bigint NOT NULL,
    proyecto_id bigint NOT NULL,
    nombre text NOT NULL,
    orden integer NOT NULL CHECK (orden > 0),
    fecha_inicio date,
    fecha_fin date,
    CHECK (fecha_fin >= fecha_inicio),
    UNIQUE (empresa_id, proyecto_id, id),
    UNIQUE (proyecto_id, orden),
    FOREIGN KEY (empresa_id, proyecto_id) REFERENCES proyectos (empresa_id, id)
);

CREATE TABLE avances (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    empresa_id bigint NOT NULL,
    proyecto_id bigint NOT NULL,
    etapa_id bigint NOT NULL,
    porcentaje_anterior numeric(5,2) NOT NULL CHECK (porcentaje_anterior BETWEEN 0 AND 100),
    porcentaje_actual numeric(5,2) NOT NULL CHECK (porcentaje_actual BETWEEN 0 AND 100),
    observacion text,
    registrado_por bigint NOT NULL,
    registrado_en timestamptz NOT NULL DEFAULT now(),
    UNIQUE (empresa_id, proyecto_id, etapa_id, id),
    FOREIGN KEY (empresa_id, proyecto_id, etapa_id) REFERENCES etapas (empresa_id, proyecto_id, id),
    FOREIGN KEY (empresa_id, registrado_por) REFERENCES usuarios (empresa_id, id)
);

CREATE TABLE evidencias (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    empresa_id bigint NOT NULL,
    proyecto_id bigint NOT NULL,
    etapa_id bigint NOT NULL,
    avance_id bigint,
    nombre_archivo text NOT NULL,
    ruta_archivo text NOT NULL,
    tipo_mime text NOT NULL CHECK (tipo_mime IN ('image/jpeg', 'image/png', 'application/pdf')),
    tamano_bytes integer NOT NULL CHECK (tamano_bytes BETWEEN 1 AND 10485760),
    descripcion text,
    registrado_por bigint NOT NULL,
    registrado_en timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (empresa_id, proyecto_id, etapa_id) REFERENCES etapas (empresa_id, proyecto_id, id),
    FOREIGN KEY (empresa_id, proyecto_id, etapa_id, avance_id)
        REFERENCES avances (empresa_id, proyecto_id, etapa_id, id),
    FOREIGN KEY (empresa_id, registrado_por) REFERENCES usuarios (empresa_id, id)
);

CREATE TABLE proveedores (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    empresa_id bigint NOT NULL REFERENCES empresas,
    nombre text NOT NULL,
    rubro text,
    contacto text,
    telefono text,
    correo text,
    activo boolean NOT NULL DEFAULT true,
    UNIQUE (empresa_id, id)
);

CREATE TABLE gastos (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    empresa_id bigint NOT NULL,
    proyecto_id bigint NOT NULL,
    proveedor_id bigint,
    concepto text NOT NULL,
    rubro text NOT NULL CHECK (rubro IN ('materiales', 'mano_de_obra', 'equipo', 'otros')),
    numero_factura text,
    monto numeric(14,2) NOT NULL CHECK (monto > 0),
    fecha date NOT NULL,
    fecha_vencimiento date CHECK (fecha_vencimiento >= fecha),
    registrado_por bigint NOT NULL,
    registrado_en timestamptz NOT NULL DEFAULT now(),
    UNIQUE (empresa_id, id),
    FOREIGN KEY (empresa_id, proyecto_id) REFERENCES proyectos (empresa_id, id),
    FOREIGN KEY (empresa_id, proveedor_id) REFERENCES proveedores (empresa_id, id),
    FOREIGN KEY (empresa_id, registrado_por) REFERENCES usuarios (empresa_id, id)
);
CREATE INDEX gastos_por_obra_fecha_idx ON gastos (empresa_id, proyecto_id, fecha);

CREATE TABLE pagos (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    empresa_id bigint NOT NULL,
    gasto_id bigint NOT NULL,
    fecha date NOT NULL,
    monto numeric(14,2) NOT NULL CHECK (monto > 0),
    referencia text,
    registrado_por bigint NOT NULL,
    FOREIGN KEY (empresa_id, gasto_id) REFERENCES gastos (empresa_id, id),
    FOREIGN KEY (empresa_id, registrado_por) REFERENCES usuarios (empresa_id, id)
);
CREATE INDEX pagos_por_gasto_idx ON pagos (empresa_id, gasto_id);

CREATE VIEW v_gastos_saldos AS
SELECT g.*, coalesce(p.pagado, 0) AS pagado,
       g.monto - coalesce(p.pagado, 0) AS saldo,
       CASE WHEN coalesce(p.pagado, 0) >= g.monto THEN 'pagado'
            WHEN coalesce(p.pagado, 0) > 0 THEN 'parcial'
            ELSE 'pendiente' END AS estado_pago
FROM gastos g
LEFT JOIN (
    SELECT empresa_id, gasto_id, sum(monto) AS pagado
    FROM pagos GROUP BY empresa_id, gasto_id
) p ON (p.empresa_id, p.gasto_id) = (g.empresa_id, g.id);

CREATE TABLE materiales (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    empresa_id bigint NOT NULL REFERENCES empresas,
    codigo text NOT NULL,
    nombre text NOT NULL,
    unidad text NOT NULL,
    UNIQUE (empresa_id, id),
    UNIQUE (empresa_id, codigo)
);

CREATE TABLE inventarios (
    empresa_id bigint NOT NULL,
    proyecto_id bigint NOT NULL,
    material_id bigint NOT NULL,
    proveedor_id bigint,
    stock_minimo numeric(14,3) NOT NULL DEFAULT 0 CHECK (stock_minimo >= 0),
    costo_unitario_referencia numeric(14,4) NOT NULL DEFAULT 0 CHECK (costo_unitario_referencia >= 0),
    PRIMARY KEY (empresa_id, proyecto_id, material_id),
    FOREIGN KEY (empresa_id, proyecto_id) REFERENCES proyectos (empresa_id, id),
    FOREIGN KEY (empresa_id, material_id) REFERENCES materiales (empresa_id, id),
    FOREIGN KEY (empresa_id, proveedor_id) REFERENCES proveedores (empresa_id, id)
);

CREATE TABLE movimientos_material (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    empresa_id bigint NOT NULL,
    proyecto_id bigint NOT NULL,
    material_id bigint NOT NULL,
    tipo text NOT NULL CHECK (tipo IN ('entrada', 'salida')),
    cantidad numeric(14,3) NOT NULL CHECK (cantidad > 0),
    costo_unitario numeric(14,4) NOT NULL CHECK (costo_unitario >= 0),
    observacion text,
    registrado_por bigint NOT NULL,
    registrado_en timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (empresa_id, proyecto_id, material_id)
        REFERENCES inventarios (empresa_id, proyecto_id, material_id),
    FOREIGN KEY (empresa_id, registrado_por) REFERENCES usuarios (empresa_id, id)
);
CREATE INDEX movimientos_por_inventario_idx
    ON movimientos_material (empresa_id, proyecto_id, material_id, registrado_en);

CREATE VIEW v_existencias AS
SELECT i.*, coalesce(m.existencia, 0) AS existencia,
       coalesce(m.existencia, 0) * i.costo_unitario_referencia AS valor_referencia,
       CASE WHEN coalesce(m.existencia, 0) <= 0 THEN 'agotado'
            WHEN m.existencia <= i.stock_minimo THEN 'stock_bajo'
            ELSE 'suficiente' END AS estado
FROM inventarios i
LEFT JOIN (
    SELECT empresa_id, proyecto_id, material_id,
           sum(CASE WHEN tipo = 'entrada' THEN cantidad ELSE -cantidad END) AS existencia
    FROM movimientos_material GROUP BY empresa_id, proyecto_id, material_id
) m USING (empresa_id, proyecto_id, material_id);

-- Datos mensuales para comparar lo planificado con lo ejecutado.
CREATE TABLE metas_mensuales (
    empresa_id bigint NOT NULL,
    proyecto_id bigint NOT NULL,
    mes date NOT NULL CHECK (extract(day FROM mes) = 1),
    presupuesto_planificado numeric(14,2) NOT NULL CHECK (presupuesto_planificado >= 0),
    avance_planificado numeric(5,2) NOT NULL CHECK (avance_planificado BETWEEN 0 AND 100),
    avance_real numeric(5,2) CHECK (avance_real BETWEEN 0 AND 100),
    PRIMARY KEY (empresa_id, proyecto_id, mes),
    FOREIGN KEY (empresa_id, proyecto_id) REFERENCES proyectos (empresa_id, id)
);

-- Para este reporte, ejecutado significa gasto registrado en el mes.
CREATE VIEW v_presupuesto_mensual AS
WITH ejecutado AS (
    SELECT empresa_id, proyecto_id, date_trunc('month', fecha::timestamp)::date AS mes,
           sum(monto) AS gasto_ejecutado
    FROM gastos GROUP BY 1, 2, 3
)
SELECT empresa_id, proyecto_id, mes, m.presupuesto_planificado,
       coalesce(e.gasto_ejecutado, 0) AS gasto_ejecutado,
       m.avance_planificado, m.avance_real
FROM metas_mensuales m FULL JOIN ejecutado e USING (empresa_id, proyecto_id, mes);

-- Una sola fuente de actividad, a partir de los registros de cada módulo.
CREATE VIEW v_actividad AS
SELECT empresa_id, proyecto_id, 'avance' AS tipo, id AS registro_id,
       registrado_en AS fecha_evento, registrado_por
FROM avances
UNION ALL
SELECT empresa_id, proyecto_id, 'gasto', id, registrado_en, registrado_por
FROM gastos
UNION ALL
SELECT empresa_id, proyecto_id, 'evidencia', id, registrado_en, registrado_por
FROM evidencias
UNION ALL
SELECT empresa_id, proyecto_id, 'asignacion', personal_id, asignado_en, NULL::bigint
FROM asignaciones_personal
UNION ALL
SELECT empresa_id, proyecto_id, 'asistencia', personal_id, registrado_en, registrado_por
FROM asistencias;

COMMIT;

-- Ejemplo de historial para conectar con Personal > Asistencia.
-- SELECT fecha, persona, obra, estado, entrada_local, salida_local, duracion_jornada
-- FROM civixor.v_asistencias
-- WHERE empresa_id = 1 AND proyecto_id = 2
--   AND fecha BETWEEN DATE '2026-11-01' AND DATE '2026-11-30'
-- ORDER BY fecha DESC, persona;

-- Ejemplo de lista para pasar asistencia con las asignaciones activas.
-- La ausencia se registra explícitamente. Una fila sin marca aparece como sin registrar.
-- SELECT p.id, p.nombre_completo, coalesce(a.estado, 'sin_registrar') AS estado
-- FROM civixor.asignaciones_personal ap
-- JOIN civixor.personal p ON (p.empresa_id, p.id) = (ap.empresa_id, ap.personal_id)
-- LEFT JOIN civixor.asistencias a
--   ON (a.empresa_id, a.proyecto_id, a.personal_id) = (ap.empresa_id, ap.proyecto_id, ap.personal_id)
--   AND a.fecha = DATE '2026-11-26'
-- WHERE ap.empresa_id = 1 AND ap.proyecto_id = 2 AND ap.activa AND p.activo
-- ORDER BY p.nombre_completo;
