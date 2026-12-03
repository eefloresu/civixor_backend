from datetime import date
from decimal import Decimal
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Path
from psycopg.errors import UniqueViolation
from pydantic import Field, model_validator

from .auth import administracion, usuario_actual
from .db import conexion
from .modelos import DatosTexto, Proyecto
from .operaciones import ID, Paginacion, obra_visible

router = APIRouter(prefix="/proyectos", tags=["Obras y avances"])


class Etapa(DatosTexto):
    nombre: str = Field(min_length=1, max_length=150)
    orden: int = Field(gt=0, le=2_147_483_647)
    fecha_inicio: Optional[date] = None
    fecha_fin: Optional[date] = None

    @model_validator(mode="after")
    def validar_fechas(self):
        if self.fecha_inicio and self.fecha_fin and self.fecha_fin < self.fecha_inicio:
            raise ValueError("La fecha fin debe ser igual o posterior al inicio.")
        return self


class ProyectoConEtapas(Proyecto):
    responsable_id: Optional[int] = Field(default=None, gt=0, le=ID)
    etapas: List[Etapa] = Field(default_factory=list, max_length=50)


class EdicionProyecto(Proyecto):
    responsable_id: Optional[int] = Field(default=None, gt=0, le=ID)
    estado: Literal["planificado", "en_curso", "pausado", "finalizado", "cancelado"]


class Avance(DatosTexto):
    porcentaje_actual: Decimal = Field(ge=0, le=100, max_digits=5, decimal_places=2)
    observacion: Optional[str] = Field(default=None, max_length=2000)


def validar_responsable(db, empresa, responsable):
    if responsable is not None and not db.execute(
        "SELECT 1 FROM civixor.personal WHERE empresa_id = %s AND id = %s AND activo",
        (empresa, responsable),
    ).fetchone():
        raise HTTPException(404, "Responsable no disponible.")


def insertar_etapa(db, empresa, proyecto, datos):
    try:
        return db.execute(
            """INSERT INTO civixor.etapas
               (empresa_id, proyecto_id, nombre, orden, fecha_inicio, fecha_fin)
               VALUES (%s, %s, %s, %s, %s, %s) RETURNING id, nombre, orden, fecha_inicio, fecha_fin""",
            (empresa, proyecto, datos.nombre, datos.orden, datos.fecha_inicio, datos.fecha_fin),
        ).fetchone()
    except UniqueViolation as error:
        raise HTTPException(409, "Ya existe una etapa con ese orden en la obra.") from error


@router.get("/{proyecto_id}")
def detalle(proyecto_id: int = Path(gt=0, le=ID), usuario=Depends(usuario_actual), db=Depends(conexion)):
    obra = obra_visible(db, usuario, proyecto_id)
    equipo = db.execute(
        """SELECT p.id, p.nombre_completo, p.cargo
           FROM civixor.asignaciones_personal a
           JOIN civixor.personal p ON (p.empresa_id, p.id) = (a.empresa_id, a.personal_id)
           WHERE a.empresa_id = %s AND a.proyecto_id = %s AND a.activa AND p.activo
           ORDER BY p.nombre_completo, p.id""",
        (usuario["empresa_id"], proyecto_id),
    ).fetchall()
    return {**obra, "personal": equipo}


@router.put("/{proyecto_id}")
def editar(datos: EdicionProyecto, proyecto_id: int = Path(gt=0, le=ID),
           usuario=Depends(administracion), db=Depends(conexion)):
    empresa = usuario["empresa_id"]
    with db.transaction():
        validar_responsable(db, empresa, datos.responsable_id)
        obra = db.execute(
            """UPDATE civixor.proyectos SET nombre = %s, cliente = %s, ubicacion = %s,
               tipo_obra = %s, descripcion = %s, presupuesto = %s, fecha_inicio = %s,
               fecha_entrega_estimada = %s, responsable_id = %s, estado = %s
               WHERE empresa_id = %s AND id = %s RETURNING *""",
            (datos.nombre, datos.cliente, datos.ubicacion, datos.tipo_obra, datos.descripcion,
             datos.presupuesto, datos.fecha_inicio, datos.fecha_entrega_estimada, datos.responsable_id,
             datos.estado, empresa, proyecto_id),
        ).fetchone()
        if not obra:
            raise HTTPException(404, "Obra no disponible.")
        return obra


@router.get("/{proyecto_id}/etapas")
def etapas(proyecto_id: int = Path(gt=0, le=ID), usuario=Depends(usuario_actual), db=Depends(conexion)):
    obra_visible(db, usuario, proyecto_id)
    return db.execute(
        """SELECT e.id, e.nombre, e.orden, e.fecha_inicio, e.fecha_fin,
                  coalesce(ultimo.porcentaje_actual, 0) AS porcentaje_actual
           FROM civixor.etapas e
           LEFT JOIN LATERAL (
               SELECT a.porcentaje_actual FROM civixor.avances a
               WHERE (a.empresa_id, a.proyecto_id, a.etapa_id) = (e.empresa_id, e.proyecto_id, e.id)
               ORDER BY a.id DESC LIMIT 1
           ) ultimo ON true
           WHERE e.empresa_id = %s AND e.proyecto_id = %s ORDER BY e.orden""",
        (usuario["empresa_id"], proyecto_id),
    ).fetchall()


@router.post("/{proyecto_id}/etapas", status_code=201)
def crear_etapa(datos: Etapa, proyecto_id: int = Path(gt=0, le=ID),
                usuario=Depends(usuario_actual), db=Depends(conexion)):
    obra_visible(db, usuario, proyecto_id, escritura=True)
    return insertar_etapa(db, usuario["empresa_id"], proyecto_id, datos)


@router.get("/{proyecto_id}/avances")
def avances(proyecto_id: int = Path(gt=0, le=ID), pagina=Depends(Paginacion),
            usuario=Depends(usuario_actual), db=Depends(conexion)):
    obra_visible(db, usuario, proyecto_id)
    return db.execute(
        """SELECT a.*, e.nombre AS etapa,
                  (SELECT count(*) FROM civixor.evidencias ev
                   WHERE (ev.empresa_id, ev.proyecto_id, ev.etapa_id, ev.avance_id) =
                         (a.empresa_id, a.proyecto_id, a.etapa_id, a.id)) AS evidencias
           FROM civixor.avances a
           JOIN civixor.etapas e ON (e.empresa_id, e.proyecto_id, e.id) =
                                    (a.empresa_id, a.proyecto_id, a.etapa_id)
           WHERE a.empresa_id = %s AND a.proyecto_id = %s
           ORDER BY a.id DESC LIMIT %s OFFSET %s""",
        (usuario["empresa_id"], proyecto_id, *pagina.parametros),
    ).fetchall()


@router.post("/{proyecto_id}/etapas/{etapa_id}/avances", status_code=201)
def registrar_avance(datos: Avance, proyecto_id: int = Path(gt=0, le=ID),
                      etapa_id: int = Path(gt=0, le=ID), usuario=Depends(usuario_actual),
                      db=Depends(conexion)):
    obra_visible(db, usuario, proyecto_id, escritura=True)
    claves = (usuario["empresa_id"], proyecto_id, etapa_id)
    with db.transaction():
        if not db.execute(
            "SELECT 1 FROM civixor.etapas WHERE empresa_id = %s AND proyecto_id = %s AND id = %s FOR UPDATE",
            claves,
        ).fetchone():
            raise HTTPException(404, "Etapa no disponible.")
        return db.execute(
            """INSERT INTO civixor.avances
               (empresa_id, proyecto_id, etapa_id, porcentaje_anterior,
                porcentaje_actual, observacion, registrado_por)
               VALUES (%s, %s, %s, coalesce((
                   SELECT porcentaje_actual FROM civixor.avances
                   WHERE empresa_id = %s AND proyecto_id = %s AND etapa_id = %s
                   ORDER BY id DESC LIMIT 1
               ), 0), %s, %s, %s) RETURNING *""",
            (*claves, *claves, datos.porcentaje_actual, datos.observacion, usuario["id"]),
        ).fetchone()
