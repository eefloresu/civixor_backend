from datetime import date
from decimal import Decimal
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import Field, model_validator

from .auth import usuario_actual
from .db import conexion
from .modelos import DatosTexto
from .operaciones import ID, Paginacion, finanzas, validar_periodo

router = APIRouter(tags=["Proveedores, gastos y pagos"])


class Proveedor(DatosTexto):
    nombre: str = Field(min_length=1, max_length=150)
    rubro: Optional[str] = Field(default=None, max_length=100)
    contacto: Optional[str] = Field(default=None, max_length=150)
    telefono: Optional[str] = Field(default=None, max_length=40)
    correo: Optional[str] = Field(default=None, max_length=254)
    activo: bool = True


class Gasto(DatosTexto):
    proyecto_id: int = Field(gt=0, le=ID)
    proveedor_id: Optional[int] = Field(default=None, gt=0, le=ID)
    concepto: str = Field(min_length=1, max_length=200)
    rubro: Literal["materiales", "mano_de_obra", "equipo", "otros"]
    numero_factura: Optional[str] = Field(default=None, max_length=100)
    monto: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    fecha: date
    fecha_vencimiento: Optional[date] = None

    @model_validator(mode="after")
    def vencimiento(self):
        if self.fecha_vencimiento and self.fecha_vencimiento < self.fecha:
            raise ValueError("El vencimiento debe ser igual o posterior al gasto.")
        return self


class Pago(DatosTexto):
    fecha: date
    monto: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    referencia: Optional[str] = Field(default=None, max_length=150)


@router.get("/proveedores")
def proveedores(pagina=Depends(Paginacion), usuario=Depends(usuario_actual), db=Depends(conexion)):
    return db.execute(
        """SELECT p.*, coalesce(g.saldo, 0) AS saldo_pendiente, g.obras, g.compras_mes
           FROM civixor.proveedores p
           LEFT JOIN LATERAL (
               SELECT sum(s.saldo) AS saldo, count(DISTINCT s.proyecto_id) AS obras,
                      coalesce(sum(s.monto) FILTER (WHERE date_trunc('month', s.fecha::timestamp) =
                          date_trunc('month', now() AT TIME ZONE 'America/Tegucigalpa')), 0) AS compras_mes
               FROM civixor.v_gastos_saldos s
               WHERE (s.empresa_id, s.proveedor_id) = (p.empresa_id, p.id)
           ) g ON true
           WHERE p.empresa_id = %s ORDER BY p.nombre, p.id LIMIT %s OFFSET %s""",
        (usuario["empresa_id"], *pagina.parametros),
    ).fetchall()


@router.post("/proveedores", status_code=201)
def crear_proveedor(datos: Proveedor, usuario=Depends(finanzas), db=Depends(conexion)):
    return db.execute(
        """INSERT INTO civixor.proveedores
           (empresa_id, nombre, rubro, contacto, telefono, correo, activo)
           VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING *""",
        (usuario["empresa_id"], datos.nombre, datos.rubro, datos.contacto,
         datos.telefono, datos.correo, datos.activo),
    ).fetchone()


@router.put("/proveedores/{proveedor_id}")
def editar_proveedor(datos: Proveedor, proveedor_id: int = Path(gt=0, le=ID),
                     usuario=Depends(finanzas), db=Depends(conexion)):
    resultado = db.execute(
        """UPDATE civixor.proveedores SET nombre = %s, rubro = %s, contacto = %s,
           telefono = %s, correo = %s, activo = %s WHERE empresa_id = %s AND id = %s RETURNING *""",
        (datos.nombre, datos.rubro, datos.contacto, datos.telefono, datos.correo,
         datos.activo, usuario["empresa_id"], proveedor_id),
    ).fetchone()
    if resultado is None:
        raise HTTPException(404, "Proveedor no disponible.")
    return resultado


@router.get("/gastos")
def gastos(proyecto_id: Optional[int] = Query(default=None, gt=0, le=ID),
           desde: Optional[date] = None, hasta: Optional[date] = None,
           pagina=Depends(Paginacion), usuario=Depends(finanzas), db=Depends(conexion)):
    validar_periodo(desde, hasta)
    return db.execute(
        """SELECT g.*, o.nombre AS obra, p.nombre AS proveedor
           FROM civixor.v_gastos_saldos g
           JOIN civixor.proyectos o ON (o.empresa_id, o.id) = (g.empresa_id, g.proyecto_id)
           LEFT JOIN civixor.proveedores p ON (p.empresa_id, p.id) = (g.empresa_id, g.proveedor_id)
           WHERE g.empresa_id = %s AND g.proyecto_id = coalesce(%s, g.proyecto_id)
             AND g.fecha >= coalesce(%s, g.fecha) AND g.fecha <= coalesce(%s, g.fecha)
           ORDER BY g.fecha DESC, g.id DESC LIMIT %s OFFSET %s""",
        (usuario["empresa_id"], proyecto_id, desde, hasta, *pagina.parametros),
    ).fetchall()


@router.post("/gastos", status_code=201)
def crear_gasto(datos: Gasto, usuario=Depends(finanzas), db=Depends(conexion)):
    empresa = usuario["empresa_id"]
    with db.transaction():
        if not db.execute(
            "SELECT 1 FROM civixor.proyectos WHERE empresa_id = %s AND id = %s",
            (empresa, datos.proyecto_id),
        ).fetchone():
            raise HTTPException(404, "Obra no disponible.")
        if datos.proveedor_id is not None and not db.execute(
            "SELECT 1 FROM civixor.proveedores WHERE empresa_id = %s AND id = %s AND activo",
            (empresa, datos.proveedor_id),
        ).fetchone():
            raise HTTPException(404, "Proveedor no disponible.")
        return db.execute(
            """INSERT INTO civixor.gastos
               (empresa_id, proyecto_id, proveedor_id, concepto, rubro, numero_factura,
                monto, fecha, fecha_vencimiento, registrado_por)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING *""",
            (empresa, datos.proyecto_id, datos.proveedor_id, datos.concepto, datos.rubro,
             datos.numero_factura, datos.monto, datos.fecha, datos.fecha_vencimiento, usuario["id"]),
        ).fetchone()


@router.get("/pagos")
def pagos(gasto_id: Optional[int] = Query(default=None, gt=0, le=ID),
          pagina=Depends(Paginacion), usuario=Depends(finanzas), db=Depends(conexion)):
    return db.execute(
        """SELECT p.*, g.concepto, g.proyecto_id, g.proveedor_id
           FROM civixor.pagos p JOIN civixor.gastos g ON (g.empresa_id, g.id) = (p.empresa_id, p.gasto_id)
           WHERE p.empresa_id = %s AND p.gasto_id = coalesce(%s, p.gasto_id)
           ORDER BY p.fecha DESC, p.id DESC LIMIT %s OFFSET %s""",
        (usuario["empresa_id"], gasto_id, *pagina.parametros),
    ).fetchall()


@router.post("/gastos/{gasto_id}/pagos", status_code=201)
def registrar_pago(datos: Pago, gasto_id: int = Path(gt=0, le=ID),
                   usuario=Depends(finanzas), db=Depends(conexion)):
    claves = (usuario["empresa_id"], gasto_id)
    with db.transaction():
        gasto = db.execute(
            "SELECT fecha FROM civixor.gastos WHERE empresa_id = %s AND id = %s FOR UPDATE", claves,
        ).fetchone()
        if gasto is None:
            raise HTTPException(404, "Gasto no disponible.")
        if datos.fecha < gasto["fecha"]:
            raise HTTPException(422, "El pago debe tener fecha igual o posterior al gasto.")
        saldo = db.execute(
            "SELECT saldo FROM civixor.v_gastos_saldos WHERE empresa_id = %s AND id = %s", claves,
        ).fetchone()["saldo"]
        if datos.monto > saldo:
            raise HTTPException(409, "El monto supera el saldo pendiente del gasto.")
        pago = db.execute(
            """INSERT INTO civixor.pagos (empresa_id, gasto_id, fecha, monto, referencia, registrado_por)
               VALUES (%s, %s, %s, %s, %s, %s) RETURNING *""",
            (*claves, datos.fecha, datos.monto, datos.referencia, usuario["id"]),
        ).fetchone()
        return {**pago, "saldo_pendiente": saldo - datos.monto}
