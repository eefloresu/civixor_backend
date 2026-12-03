import csv
import io
from datetime import date
from decimal import Decimal
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from fastapi.responses import Response
from pydantic import Field

from .auth import usuario_actual
from .db import conexion
from .modelos import DatosTexto
from .operaciones import ID, Paginacion, finanzas, validar_periodo

router = APIRouter(tags=["Actividad y reportes"])


class Meta(DatosTexto):
    presupuesto_planificado: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
    avance_planificado: Decimal = Field(ge=0, le=100, max_digits=5, decimal_places=2)
    avance_real: Optional[Decimal] = Field(default=None, ge=0, le=100, max_digits=5, decimal_places=2)


@router.get("/actividad")
def actividad(
    proyecto_id: Optional[int] = Query(default=None, gt=0, le=ID),
    tipo: Optional[Literal["avance", "gasto", "evidencia", "asignacion", "asistencia"]] = None,
    desde: Optional[date] = None, hasta: Optional[date] = None, pagina=Depends(Paginacion),
    usuario=Depends(usuario_actual), db=Depends(conexion),
):
    validar_periodo(desde, hasta)
    puede_ver = usuario["rol"] in ("administrador", "gerente", "finanzas")
    return db.execute(
        """SELECT a.proyecto_id, o.nombre AS obra, a.tipo, a.registro_id, a.fecha_evento,
                  persona.nombre_completo AS registrado_por
           FROM civixor.v_actividad a
           JOIN civixor.proyectos o ON (o.empresa_id, o.id) = (a.empresa_id, a.proyecto_id)
           LEFT JOIN civixor.usuarios u ON (u.empresa_id, u.id) = (a.empresa_id, a.registrado_por)
           LEFT JOIN civixor.personal persona ON (persona.empresa_id, persona.id) = (u.empresa_id, u.personal_id)
           WHERE a.empresa_id = %s AND a.proyecto_id = coalesce(%s, a.proyecto_id)
             AND a.tipo = coalesce(%s, a.tipo)
             AND (a.tipo NOT IN ('gasto', 'asistencia', 'asignacion') OR %s
                  OR (%s = 'residente' AND a.tipo IN ('asistencia', 'asignacion')))
             AND (a.fecha_evento AT TIME ZONE 'America/Tegucigalpa')::date
                   BETWEEN coalesce(%s, '-infinity'::date) AND coalesce(%s, 'infinity'::date)
             AND (%s <> 'residente' OR o.responsable_id = %s OR EXISTS (
                 SELECT 1 FROM civixor.asignaciones_personal ap
                 WHERE (ap.empresa_id, ap.proyecto_id) = (a.empresa_id, a.proyecto_id)
                   AND ap.personal_id = %s AND ap.activa
             ))
           ORDER BY a.fecha_evento DESC, a.tipo, a.proyecto_id, a.registro_id DESC
           LIMIT %s OFFSET %s""",
        (usuario["empresa_id"], proyecto_id, tipo, puede_ver, usuario["rol"], desde, hasta,
         usuario["rol"], usuario["personal_id"], usuario["personal_id"], *pagina.parametros),
    ).fetchall()


@router.put("/proyectos/{proyecto_id}/metas/{mes}")
def guardar_meta(datos: Meta, mes: date, proyecto_id: int = Path(gt=0, le=ID),
                 usuario=Depends(finanzas), db=Depends(conexion)):
    if mes.day != 1:
        raise HTTPException(422, "El mes debe indicarse con su primer día.")
    resultado = db.execute(
        """INSERT INTO civixor.metas_mensuales
           (empresa_id, proyecto_id, mes, presupuesto_planificado, avance_planificado, avance_real)
           SELECT empresa_id, id, %s, %s, %s, %s FROM civixor.proyectos
           WHERE empresa_id = %s AND id = %s
           ON CONFLICT (empresa_id, proyecto_id, mes) DO UPDATE SET
               presupuesto_planificado = excluded.presupuesto_planificado,
               avance_planificado = excluded.avance_planificado, avance_real = excluded.avance_real
           RETURNING *""",
        (mes, datos.presupuesto_planificado, datos.avance_planificado,
         datos.avance_real, usuario["empresa_id"], proyecto_id),
    ).fetchone()
    if not resultado:
        raise HTTPException(404, "Obra no disponible.")
    return resultado


def presupuesto(db, empresa, proyecto, desde, hasta):
    validar_periodo(desde, hasta)
    if desde.day != 1 or hasta.day != 1:
        raise HTTPException(422, "Indica cada mes con su primer día.")
    return db.execute(
        """SELECT r.proyecto_id, o.nombre AS obra, r.mes, r.presupuesto_planificado,
                  r.gasto_ejecutado, r.avance_planificado, r.avance_real
           FROM civixor.v_presupuesto_mensual r
           JOIN civixor.proyectos o ON (o.empresa_id, o.id) = (r.empresa_id, r.proyecto_id)
           WHERE r.empresa_id = %s AND r.proyecto_id = coalesce(%s, r.proyecto_id)
             AND r.mes BETWEEN %s AND %s ORDER BY r.mes, o.nombre, r.proyecto_id""",
        (empresa, proyecto, desde, hasta),
    ).fetchall()


@router.get("/reportes/presupuesto-mensual")
def reporte_mensual(desde: date, hasta: date, proyecto_id: Optional[int] = Query(default=None, gt=0, le=ID),
                    usuario=Depends(finanzas), db=Depends(conexion)):
    return presupuesto(db, usuario["empresa_id"], proyecto_id, desde, hasta)


@router.get("/reportes/presupuesto-mensual.csv")
def exportar(desde: date, hasta: date, proyecto_id: Optional[int] = Query(default=None, gt=0, le=ID),
             usuario=Depends(finanzas), db=Depends(conexion)):
    filas = presupuesto(db, usuario["empresa_id"], proyecto_id, desde, hasta)
    salida = io.StringIO()
    campos = ("proyecto_id", "obra", "mes", "presupuesto_planificado",
              "gasto_ejecutado", "avance_planificado", "avance_real")
    escritor = csv.DictWriter(salida, fieldnames=campos)
    escritor.writeheader()
    for fila in filas:
        obra = fila["obra"]
        if obra.lstrip().startswith(("=", "+", "-", "@")) or obra.startswith(("\t", "\r", "\n")):
            obra = "'" + obra
        escritor.writerow({**fila, "obra": obra})
    return Response("\ufeff" + salida.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="presupuesto-mensual.csv"'})


@router.get("/reportes/gastos-por-rubro")
def gastos_por_rubro(desde: date, hasta: date,
                     proyecto_id: Optional[int] = Query(default=None, gt=0, le=ID),
                     usuario=Depends(finanzas), db=Depends(conexion)):
    validar_periodo(desde, hasta)
    return db.execute(
        """SELECT rubro, sum(monto) AS total, count(*) AS registros
           FROM civixor.gastos WHERE empresa_id = %s AND proyecto_id = coalesce(%s, proyecto_id)
             AND fecha BETWEEN %s AND %s GROUP BY rubro ORDER BY total DESC, rubro""",
        (usuario["empresa_id"], proyecto_id, desde, hasta),
    ).fetchall()
