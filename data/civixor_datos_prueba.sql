-- Ejecutar en la base de desarrollo después de civixor_postgresql.sql.
-- En DBeaver usa Ejecutar script SQL. Una segunda ejecución omite la empresa demo.
BEGIN;
SET LOCAL search_path TO civixor, public;
SELECT pg_advisory_xact_lock(691302026);

DO $seed$
DECLARE
    empresa bigint;
    admin_id bigint;
    residente_id bigint;
    residente_persona bigint;
    trabajador bigint;
    obra bigint;
    obra2 bigint;
    etapa bigint;
    avance bigint;
    prov bigint;
    gasto bigint;
    material bigint;
    hoy date := (now() AT TIME ZONE 'America/Tegucigalpa')::date;
    mes date := date_trunc('month', hoy::timestamp)::date;
BEGIN
    IF EXISTS (
        SELECT 1 FROM empresas e JOIN usuarios u ON u.empresa_id = e.id
        WHERE e.nombre = 'Constructora Demo Civixor' AND lower(u.correo_acceso) = 'admin@civixor-demo.com'
    ) THEN
        RAISE NOTICE 'Los datos de demostración ya existen.';
        RETURN;
    END IF;

    INSERT INTO empresas (nombre, ubicacion)
    VALUES ('Constructora Demo Civixor', 'Tegucigalpa, Honduras') RETURNING id INTO empresa;
    INSERT INTO suscripciones (empresa_id, plan_codigo, ciclo, precio_contratado, fecha_renovacion)
    SELECT empresa, codigo, 'mensual', precio_mensual, hoy + 30
    FROM planes WHERE codigo = 'profesional';
    IF NOT FOUND THEN RAISE EXCEPTION 'Falta el plan profesional del esquema inicial.'; END IF;

    WITH equipo AS (
        INSERT INTO personal (empresa_id, nombre_completo, cargo, correo)
        SELECT empresa, nombre, cargo, correo FROM (VALUES
            ('Ana Torres', 'Administradora', 'admin@civixor-demo.com'),
            ('Mario Ruiz', 'Gerente de obras', 'gerencia@civixor-demo.com'),
            ('Carlos Mejía', 'Residente de obra', 'residente@civixor-demo.com'),
            ('Sofía Martínez', 'Contadora', 'finanzas@civixor-demo.com'),
            ('María Reyes', 'Asistente de obra', 'colaborador@civixor-demo.com')
        ) AS datos(nombre, cargo, correo)
        RETURNING id, correo
    )
    INSERT INTO usuarios (empresa_id, personal_id, correo_acceso, contrasena_hash, rol, terminos_aceptados_en)
    SELECT empresa, equipo.id, equipo.correo, '$argon2id$v=19$m=65536,t=3,p=4$pxiFFXPx+LueWI0iyvoMoA$ZKnz1WyCU05rQkeM/VOX7NnB+bk/Ytj5Qk4+OG7cVpY', roles.rol, now()
    FROM equipo JOIN (VALUES
        ('admin@civixor-demo.com', 'administrador'),
        ('gerencia@civixor-demo.com', 'gerente'),
        ('residente@civixor-demo.com', 'residente'),
        ('finanzas@civixor-demo.com', 'finanzas'),
        ('colaborador@civixor-demo.com', 'colaborador')
    ) AS roles(correo, rol) USING (correo);
    SELECT id INTO STRICT admin_id FROM usuarios WHERE empresa_id = empresa AND rol = 'administrador';
    SELECT id, personal_id INTO STRICT residente_id, residente_persona
    FROM usuarios WHERE empresa_id = empresa AND rol = 'residente';

    INSERT INTO personal (empresa_id, nombre_completo, cargo)
    VALUES (empresa, 'Luis García', 'Electricista') RETURNING id INTO trabajador;

    INSERT INTO proyectos (empresa_id, responsable_id, nombre, cliente, ubicacion, tipo_obra,
                            presupuesto, fecha_inicio, fecha_entrega_estimada, estado)
    VALUES (empresa, residente_persona, 'Residencial Los Olivos', 'Grupo Olivos Demo',
            'Tegucigalpa', 'Residencial', 285000, hoy - 60, hoy + 60, 'en_curso') RETURNING id INTO obra;
    INSERT INTO proyectos (empresa_id, nombre, cliente, ubicacion, tipo_obra, presupuesto,
                            fecha_inicio, fecha_entrega_estimada, estado)
    VALUES (empresa, 'Casa Rivera', 'Familia Rivera Demo', 'Valle de Ángeles', 'Residencial',
            72500, hoy + 7, hoy + 100, 'planificado') RETURNING id INTO obra2;

    INSERT INTO asignaciones_personal (empresa_id, proyecto_id, personal_id)
    VALUES (empresa, obra, residente_persona), (empresa, obra, trabajador), (empresa, obra2, trabajador);
    INSERT INTO asistencias (empresa_id, proyecto_id, personal_id, fecha, estado,
                              entrada, salida, observacion, registrado_por)
    VALUES
        (empresa, obra, trabajador, hoy - 2, 'presente',
         ((hoy - 2) + time '07:00') AT TIME ZONE 'America/Tegucigalpa',
         ((hoy - 2) + time '16:00') AT TIME ZONE 'America/Tegucigalpa', NULL, residente_id),
        (empresa, obra, trabajador, hoy - 1, 'tarde',
         ((hoy - 1) + time '07:25') AT TIME ZONE 'America/Tegucigalpa',
         ((hoy - 1) + time '16:00') AT TIME ZONE 'America/Tegucigalpa', 'Ingreso después de las 07:00', residente_id),
        (empresa, obra, residente_persona, hoy - 1, 'justificado', NULL, NULL, 'Visita técnica programada', admin_id),
        (empresa, obra, trabajador, hoy, 'ausente', NULL, NULL, NULL, residente_id);

    INSERT INTO etapas (empresa_id, proyecto_id, nombre, orden, fecha_inicio, fecha_fin)
    VALUES (empresa, obra, 'Cimentación', 1, hoy - 60, hoy - 25),
           (empresa, obra, 'Acabados', 3, hoy + 20, hoy + 60),
           (empresa, obra2, 'Planificación', 1, hoy + 7, hoy + 15);
    INSERT INTO etapas (empresa_id, proyecto_id, nombre, orden, fecha_inicio, fecha_fin)
    VALUES (empresa, obra, 'Estructura', 2, hoy - 24, hoy + 19) RETURNING id INTO etapa;
    INSERT INTO avances (empresa_id, proyecto_id, etapa_id, porcentaje_anterior,
                         porcentaje_actual, observacion, registrado_por, registrado_en)
    VALUES (empresa, obra, etapa, 0, 30, 'Armado de columnas', residente_id, now() - interval '7 days');
    INSERT INTO avances (empresa_id, proyecto_id, etapa_id, porcentaje_anterior,
                         porcentaje_actual, observacion, registrado_por)
    VALUES (empresa, obra, etapa, 30, 65, 'Avance de estructura', residente_id) RETURNING id INTO avance;
    INSERT INTO evidencias (empresa_id, proyecto_id, etapa_id, avance_id, nombre_archivo,
                            ruta_archivo, tipo_mime, tamano_bytes, descripcion, registrado_por)
    VALUES (empresa, obra, etapa, avance, 'Ilustracion-obra.png', 'demo-civixor-obra.png',
            'image/png', 340661, 'Ilustración de prueba para descargar desde Civixor', residente_id);

    INSERT INTO proveedores (empresa_id, nombre, rubro, contacto, telefono, correo)
    VALUES (empresa, 'Ferretería El Constructor Demo', 'Materiales', 'Marta Díaz',
            '+504 0000-0000', 'proveedor@civixor-demo.com') RETURNING id INTO prov;
    INSERT INTO gastos (empresa_id, proyecto_id, proveedor_id, concepto, rubro,
                         numero_factura, monto, fecha, fecha_vencimiento, registrado_por)
    VALUES (empresa, obra, prov, 'Compra de cemento', 'materiales', 'DEMO-001',
            12400, hoy, hoy + 15, admin_id) RETURNING id INTO gasto;
    INSERT INTO gastos (empresa_id, proyecto_id, concepto, rubro, monto, fecha, registrado_por)
    VALUES (empresa, obra, 'Planilla semanal', 'mano_de_obra', 3800, hoy, admin_id);
    INSERT INTO pagos (empresa_id, gasto_id, fecha, monto, referencia, registrado_por)
    VALUES (empresa, gasto, hoy, 5000, 'DEMO-PAGO-001', admin_id);

    INSERT INTO materiales (empresa_id, codigo, nombre, unidad)
    VALUES (empresa, 'DEMO-MAT-001', 'Cemento gris 42.5 kg', 'bolsa') RETURNING id INTO material;
    INSERT INTO inventarios (empresa_id, proyecto_id, material_id, proveedor_id,
                             stock_minimo, costo_unitario_referencia)
    VALUES (empresa, obra, material, prov, 25, 248);
    INSERT INTO movimientos_material (empresa_id, proyecto_id, material_id, tipo,
                                       cantidad, costo_unitario, observacion, registrado_por)
    VALUES (empresa, obra, material, 'entrada', 50, 248, 'Factura DEMO-001', admin_id),
           (empresa, obra, material, 'salida', 30, 248, 'Consumo de estructura', residente_id);

    INSERT INTO metas_mensuales (empresa_id, proyecto_id, mes, presupuesto_planificado,
                                 avance_planificado, avance_real)
    VALUES (empresa, obra, mes, 20000, 60, 65),
           (empresa, obra, (mes - interval '1 month')::date, 15000, 25, 30),
           (empresa, obra2, mes, 5000, 0, NULL);
END
$seed$;
COMMIT;
