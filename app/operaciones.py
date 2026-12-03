from datetime import date
from typing import Optional

from fastapi import Depends, HTTPException, Query

from .auth import usuario_actual

ID = 2**63 - 1


class Paginacion:
    def __init__(
        self, limite: int = Query(50, ge=1, le=200),
        desplazamiento: int = Query(0, ge=0, le=2_147_483_647),
    ):
        self.parametros = (limite, desplazamiento)


def validar_periodo(desde: Optional[date], hasta: Optional[date]):
    if desde and hasta and desde > hasta:
        raise HTTPException(422, "La fecha final debe ser igual o posterior a la inicial.")


def finanzas(usuario=Depends(usuario_actual)):
    if usuario["rol"] not in ("administrador", "gerente", "finanzas"):
        raise HTTPException(403, "Tu rol no permite gestionar las finanzas.")
    return usuario


def obra_visible(db, usuario, proyecto_id, escritura=False):
    rol = usuario["rol"]
    if escritura and rol not in ("administrador", "gerente", "residente"):
        raise HTTPException(403, "Tu rol no permite modificar esta obra.")
    obra = db.execute(
        """SELECT o.* FROM civixor.proyectos o
           WHERE o.empresa_id = %s AND o.id = %s
             AND (%s <> 'residente' OR o.responsable_id = %s OR EXISTS (
                 SELECT 1 FROM civixor.asignaciones_personal a
                 WHERE (a.empresa_id, a.proyecto_id) = (o.empresa_id, o.id)
                   AND a.personal_id = %s AND a.activa
             ))""",
        (usuario["empresa_id"], proyecto_id, rol, usuario["personal_id"], usuario["personal_id"]),
    ).fetchone()
    if not obra:
        raise HTTPException(404, "Obra no disponible.")
    if escritura and obra["estado"] in ("cancelado", "finalizado"):
        raise HTTPException(409, "La obra está cerrada.")
    return obra
