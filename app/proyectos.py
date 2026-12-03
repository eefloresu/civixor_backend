from fastapi import APIRouter, Depends

from .auth import administracion, usuario_actual
from .db import conexion
from .obras import ProyectoConEtapas, insertar_etapa, validar_responsable

router = APIRouter(prefix="/proyectos", tags=["Proyectos"])


@router.get("")
def listar_proyectos(usuario=Depends(usuario_actual), db=Depends(conexion)):
    return db.execute(
        """SELECT id, nombre, ubicacion, estado, fecha_inicio, fecha_entrega_estimada
           FROM civixor.proyectos WHERE empresa_id = %s ORDER BY nombre, id""",
        (usuario["empresa_id"],),
    ).fetchall()


@router.post("", status_code=201)
def crear_proyecto(datos: ProyectoConEtapas, usuario=Depends(administracion), db=Depends(conexion)):
    empresa = usuario["empresa_id"]
    with db.transaction():
        validar_responsable(db, empresa, datos.responsable_id)
        obra = db.execute(
            """INSERT INTO civixor.proyectos
               (empresa_id, nombre, cliente, ubicacion, tipo_obra, descripcion,
                presupuesto, fecha_inicio, fecha_entrega_estimada, responsable_id)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
               RETURNING id, nombre, ubicacion, estado, fecha_inicio, fecha_entrega_estimada""",
            (empresa, datos.nombre, datos.cliente, datos.ubicacion, datos.tipo_obra,
             datos.descripcion, datos.presupuesto, datos.fecha_inicio, datos.fecha_entrega_estimada,
             datos.responsable_id),
        ).fetchone()
        for etapa in datos.etapas:
            insertar_etapa(db, empresa, obra["id"], etapa)
        return obra
