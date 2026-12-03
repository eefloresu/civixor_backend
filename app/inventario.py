from decimal import Decimal
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from psycopg.errors import UniqueViolation
from pydantic import Field

from .auth import administracion, usuario_actual
from .db import conexion
from .modelos import DatosTexto
from .operaciones import ID, Paginacion, obra_visible

router = APIRouter(tags=["Materiales e inventario"])


class Material(DatosTexto):
    codigo: str = Field(min_length=1, max_length=50)
    nombre: str = Field(min_length=1, max_length=150)
    unidad: str = Field(min_length=1, max_length=40)


class Inventario(DatosTexto):
    proveedor_id: Optional[int] = Field(default=None, gt=0, le=ID)
    stock_minimo: Decimal = Field(default=0, ge=0, max_digits=14, decimal_places=3)
    costo_unitario_referencia: Decimal = Field(default=0, ge=0, max_digits=14, decimal_places=4)


class Movimiento(DatosTexto):
    tipo: Literal["entrada", "salida"]
    cantidad: Decimal = Field(gt=0, max_digits=14, decimal_places=3)
    costo_unitario: Decimal = Field(ge=0, max_digits=14, decimal_places=4)
    observacion: Optional[str] = Field(default=None, max_length=500)


@router.get("/materiales")
def materiales(pagina=Depends(Paginacion), usuario=Depends(usuario_actual), db=Depends(conexion)):
    return db.execute(
        """SELECT id, codigo, nombre, unidad FROM civixor.materiales
           WHERE empresa_id = %s ORDER BY nombre, id LIMIT %s OFFSET %s""",
        (usuario["empresa_id"], *pagina.parametros),
    ).fetchall()


@router.post("/materiales", status_code=201)
def crear_material(datos: Material, usuario=Depends(administracion), db=Depends(conexion)):
    try:
        return db.execute(
            """INSERT INTO civixor.materiales (empresa_id, codigo, nombre, unidad)
               VALUES (%s, %s, %s, %s) RETURNING id, codigo, nombre, unidad""",
            (usuario["empresa_id"], datos.codigo, datos.nombre, datos.unidad),
        ).fetchone()
    except UniqueViolation as error:
        raise HTTPException(409, "Ya existe un material con ese código.") from error


@router.get("/inventarios")
def inventarios(proyecto_id: Optional[int] = Query(default=None, gt=0, le=ID),
                pagina=Depends(Paginacion), usuario=Depends(usuario_actual), db=Depends(conexion)):
    return db.execute(
        """SELECT i.*, m.codigo, m.nombre AS material, m.unidad, o.nombre AS obra,
                  p.nombre AS proveedor, coalesce(consumo.cantidad, 0) AS consumo_semanal
           FROM civixor.v_existencias i
           JOIN civixor.materiales m ON (m.empresa_id, m.id) = (i.empresa_id, i.material_id)
           JOIN civixor.proyectos o ON (o.empresa_id, o.id) = (i.empresa_id, i.proyecto_id)
           LEFT JOIN civixor.proveedores p ON (p.empresa_id, p.id) = (i.empresa_id, i.proveedor_id)
           LEFT JOIN LATERAL (
               SELECT sum(mm.cantidad) AS cantidad FROM civixor.movimientos_material mm
               WHERE (mm.empresa_id, mm.proyecto_id, mm.material_id) =
                     (i.empresa_id, i.proyecto_id, i.material_id) AND mm.tipo = 'salida'
                 AND mm.registrado_en >=
                     (date_trunc('week', now() AT TIME ZONE 'America/Tegucigalpa')
                         AT TIME ZONE 'America/Tegucigalpa')
           ) consumo ON true
           WHERE i.empresa_id = %s AND i.proyecto_id = coalesce(%s, i.proyecto_id)
             AND (%s <> 'residente' OR o.responsable_id = %s OR EXISTS (
                 SELECT 1 FROM civixor.asignaciones_personal a
                 WHERE (a.empresa_id, a.proyecto_id) = (i.empresa_id, i.proyecto_id)
                   AND a.personal_id = %s AND a.activa
             ))
           ORDER BY o.nombre, m.nombre, i.proyecto_id, i.material_id LIMIT %s OFFSET %s""",
        (usuario["empresa_id"], proyecto_id, usuario["rol"], usuario["personal_id"],
         usuario["personal_id"], *pagina.parametros),
    ).fetchall()


@router.put("/proyectos/{proyecto_id}/inventarios/{material_id}")
def configurar(datos: Inventario, proyecto_id: int = Path(gt=0, le=ID),
               material_id: int = Path(gt=0, le=ID), usuario=Depends(usuario_actual),
               db=Depends(conexion)):
    obra_visible(db, usuario, proyecto_id, escritura=True)
    empresa = usuario["empresa_id"]
    with db.transaction():
        if not db.execute(
            "SELECT 1 FROM civixor.materiales WHERE empresa_id = %s AND id = %s",
            (empresa, material_id),
        ).fetchone():
            raise HTTPException(404, "Material no disponible.")
        if datos.proveedor_id is not None and not db.execute(
            "SELECT 1 FROM civixor.proveedores WHERE empresa_id = %s AND id = %s AND activo",
            (empresa, datos.proveedor_id),
        ).fetchone():
            raise HTTPException(404, "Proveedor no disponible.")
        return db.execute(
            """INSERT INTO civixor.inventarios
               (empresa_id, proyecto_id, material_id, proveedor_id, stock_minimo, costo_unitario_referencia)
               VALUES (%s, %s, %s, %s, %s, %s)
               ON CONFLICT (empresa_id, proyecto_id, material_id) DO UPDATE
               SET proveedor_id = excluded.proveedor_id, stock_minimo = excluded.stock_minimo,
                   costo_unitario_referencia = excluded.costo_unitario_referencia RETURNING *""",
            (empresa, proyecto_id, material_id, datos.proveedor_id, datos.stock_minimo,
             datos.costo_unitario_referencia),
        ).fetchone()


@router.get("/proyectos/{proyecto_id}/inventarios/{material_id}/movimientos")
def movimientos(proyecto_id: int = Path(gt=0, le=ID), material_id: int = Path(gt=0, le=ID),
                pagina=Depends(Paginacion), usuario=Depends(usuario_actual), db=Depends(conexion)):
    obra_visible(db, usuario, proyecto_id)
    return db.execute(
        """SELECT * FROM civixor.movimientos_material
           WHERE empresa_id = %s AND proyecto_id = %s AND material_id = %s
           ORDER BY id DESC LIMIT %s OFFSET %s""",
        (usuario["empresa_id"], proyecto_id, material_id, *pagina.parametros),
    ).fetchall()


@router.post("/proyectos/{proyecto_id}/inventarios/{material_id}/movimientos", status_code=201)
def registrar_movimiento(datos: Movimiento, proyecto_id: int = Path(gt=0, le=ID),
                         material_id: int = Path(gt=0, le=ID), usuario=Depends(usuario_actual),
                         db=Depends(conexion)):
    obra_visible(db, usuario, proyecto_id, escritura=True)
    claves = (usuario["empresa_id"], proyecto_id, material_id)
    with db.transaction():
        if not db.execute(
            """SELECT 1 FROM civixor.inventarios
               WHERE empresa_id = %s AND proyecto_id = %s AND material_id = %s FOR UPDATE""", claves,
        ).fetchone():
            raise HTTPException(404, "Primero configura el inventario del material en la obra.")
        existencia = db.execute(
            """SELECT existencia FROM civixor.v_existencias
               WHERE empresa_id = %s AND proyecto_id = %s AND material_id = %s""", claves,
        ).fetchone()["existencia"]
        if datos.tipo == "salida" and datos.cantidad > existencia:
            raise HTTPException(409, "La salida supera la existencia del material.")
        movimiento = db.execute(
            """INSERT INTO civixor.movimientos_material
               (empresa_id, proyecto_id, material_id, tipo, cantidad,
                costo_unitario, observacion, registrado_por)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING *""",
            (*claves, datos.tipo, datos.cantidad, datos.costo_unitario, datos.observacion, usuario["id"]),
        ).fetchone()
        diferencia = datos.cantidad if datos.tipo == "entrada" else -datos.cantidad
        return {**movimiento, "existencia": existencia + diferencia}
