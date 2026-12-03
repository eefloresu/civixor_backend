from datetime import date
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Path, Query

from .auth import usuario_actual
from .db import conexion
from .modelos import MarcaAsistencia

router = APIRouter(prefix="/proyectos/{proyecto_id}/asistencia", tags=["Asistencia"])
zona_honduras = ZoneInfo("America/Tegucigalpa")


def obra_autorizada(
    proyecto_id: int = Path(gt=0, le=2**63 - 1),
    usuario=Depends(usuario_actual),
    db=Depends(conexion),
):
    if usuario["rol"] not in ("administrador", "gerente", "residente"):
        raise HTTPException(403, "Tu rol no permite gestionar asistencia.")
    obra = db.execute(
        """SELECT o.id FROM civixor.proyectos o
           WHERE o.empresa_id = %s AND o.id = %s
             AND (%s <> 'residente' OR o.responsable_id = %s OR EXISTS (
                 SELECT 1 FROM civixor.asignaciones_personal a
                 WHERE (a.empresa_id, a.proyecto_id) = (o.empresa_id, o.id)
                   AND a.personal_id = %s AND a.activa
             ))""",
        (usuario["empresa_id"], proyecto_id, usuario["rol"],
         usuario["personal_id"], usuario["personal_id"]),
    ).fetchone()
    if obra is None:
        raise HTTPException(404, "Obra no disponible.")
    return usuario


@router.get("/lista")
def pasar_lista(
    proyecto_id: int,
    fecha: date,
    usuario=Depends(obra_autorizada),
    db=Depends(conexion),
):
    return db.execute(
        """SELECT p.id AS personal_id, p.nombre_completo, p.cargo, %s::date AS fecha,
                  coalesce(a.estado, 'sin_registrar') AS estado, a.entrada, a.salida, a.observacion
           FROM civixor.asignaciones_personal ap
           JOIN civixor.personal p ON (p.empresa_id, p.id) = (ap.empresa_id, ap.personal_id)
           LEFT JOIN civixor.asistencias a
             ON (a.empresa_id, a.proyecto_id, a.personal_id) =
                (ap.empresa_id, ap.proyecto_id, ap.personal_id) AND a.fecha = %s
           WHERE ap.empresa_id = %s AND ap.proyecto_id = %s
             AND ((ap.activa AND p.activo) OR a.fecha IS NOT NULL)
           ORDER BY p.nombre_completo, p.id""",
        (fecha, fecha, usuario["empresa_id"], proyecto_id),
    ).fetchall()


@router.get("/historial")
def historial(
    proyecto_id: int,
    desde: date,
    hasta: date,
    limite: int = Query(100, ge=1, le=500),
    desplazamiento: int = Query(0, ge=0, le=2_147_483_647),
    usuario=Depends(obra_autorizada),
    db=Depends(conexion),
):
    if hasta < desde:
        raise HTTPException(422, "La fecha final debe ser igual o posterior a la inicial.")
    return db.execute(
        """SELECT personal_id, persona, fecha, estado, entrada, salida, entrada_local,
                  salida_local, observacion, registrado_por, registrado_en,
                  extract(epoch FROM duracion_jornada)::double precision AS duracion_segundos
           FROM civixor.v_asistencias
           WHERE empresa_id = %s AND proyecto_id = %s AND fecha BETWEEN %s AND %s
           ORDER BY fecha DESC, persona, personal_id LIMIT %s OFFSET %s""",
        (usuario["empresa_id"], proyecto_id, desde, hasta, limite, desplazamiento),
    ).fetchall()


@router.put("/{fecha}/{personal_id}")
def guardar_asistencia(
    proyecto_id: int,
    fecha: date,
    datos: MarcaAsistencia,
    personal_id: int = Path(gt=0, le=2**63 - 1),
    usuario=Depends(obra_autorizada),
    db=Depends(conexion),
):
    if datos.entrada is not None and datos.entrada.astimezone(zona_honduras).date() != fecha:
        raise HTTPException(422, "La entrada debe corresponder a la fecha de la jornada en Honduras.")
    marca = db.execute(
        """INSERT INTO civixor.asistencias
           (empresa_id, proyecto_id, personal_id, fecha, estado, entrada, salida,
            observacion, registrado_por)
           SELECT ap.empresa_id, ap.proyecto_id, ap.personal_id, %s, %s, %s, %s, %s, %s
           FROM civixor.asignaciones_personal ap
           JOIN civixor.personal p ON (p.empresa_id, p.id) = (ap.empresa_id, ap.personal_id)
           JOIN civixor.proyectos o ON (o.empresa_id, o.id) = (ap.empresa_id, ap.proyecto_id)
           WHERE ap.empresa_id = %s AND ap.proyecto_id = %s AND ap.personal_id = %s
             AND ap.activa AND p.activo AND o.estado NOT IN ('finalizado', 'cancelado')
           ON CONFLICT (empresa_id, proyecto_id, personal_id, fecha) DO UPDATE
           SET estado = excluded.estado, entrada = excluded.entrada, salida = excluded.salida,
               observacion = excluded.observacion, registrado_por = excluded.registrado_por,
               registrado_en = now()
           RETURNING personal_id, proyecto_id, fecha, estado, entrada, salida,
                     observacion, registrado_por, registrado_en""",
        (fecha, datos.estado, datos.entrada, datos.salida, datos.observacion,
         usuario["id"], usuario["empresa_id"], proyecto_id, personal_id),
    ).fetchone()
    if marca is None:
        raise HTTPException(404, "No hay una asignación activa para esta persona en la obra.")
    return marca
