from fastapi import APIRouter, Depends

from .auth import usuario_actual
from .db import conexion

router = APIRouter(tags=["Planes y empresa"])


@router.get("/planes")
def planes(db=Depends(conexion)):
    return db.execute(
        """SELECT codigo, nombre, precio_mensual, limite_proyectos, limite_usuarios
           FROM civixor.planes ORDER BY precio_mensual, codigo"""
    ).fetchall()


@router.get("/empresa")
def empresa_actual(usuario=Depends(usuario_actual), db=Depends(conexion)):
    return db.execute(
        """SELECT e.id, e.nombre, e.ubicacion, s.plan_codigo, s.ciclo, s.fecha_renovacion,
                  pl.nombre AS plan, pl.limite_proyectos, pl.limite_usuarios
           FROM civixor.empresas e
           LEFT JOIN civixor.suscripciones s ON s.empresa_id = e.id
           LEFT JOIN civixor.planes pl ON pl.codigo = s.plan_codigo
           WHERE e.id = %s""",
        (usuario["empresa_id"],),
    ).fetchone()
