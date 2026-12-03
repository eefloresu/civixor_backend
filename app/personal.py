from fastapi import APIRouter, Depends, HTTPException, Path, Query

from .auth import administracion, usuario_actual
from .db import conexion
from .modelos import Persona

router = APIRouter(prefix="/personal", tags=["Personal"])


@router.get("")
def listar_personal(
    limite: int = Query(50, ge=1, le=100),
    desplazamiento: int = Query(0, ge=0, le=2_147_483_647),
    usuario=Depends(usuario_actual),
    db=Depends(conexion),
):
    return db.execute(
        """SELECT id, nombre_completo, cargo, correo, telefono, acceso, estado_asignacion
           FROM civixor.v_personal WHERE empresa_id = %s AND activo
           ORDER BY nombre_completo, id LIMIT %s OFFSET %s""",
        (usuario["empresa_id"], limite, desplazamiento),
    ).fetchall()


@router.post("", status_code=201)
def agregar_persona(datos: Persona, usuario=Depends(administracion), db=Depends(conexion)):
    return db.execute(
        """INSERT INTO civixor.personal (empresa_id, nombre_completo, cargo, correo, telefono)
           VALUES (%s, %s, %s, %s, %s)
           RETURNING id, nombre_completo, cargo, correo, telefono, activo""",
        (usuario["empresa_id"], datos.nombre_completo, datos.cargo, datos.correo, datos.telefono),
    ).fetchone()


@router.put("/{personal_id}/obras/{proyecto_id}")
def asignar_persona(
    personal_id: int = Path(gt=0, le=2**63 - 1),
    proyecto_id: int = Path(gt=0, le=2**63 - 1),
    usuario=Depends(administracion),
    db=Depends(conexion),
):
    asignacion = db.execute(
        """INSERT INTO civixor.asignaciones_personal (empresa_id, proyecto_id, personal_id)
           SELECT p.empresa_id, o.id, p.id
           FROM civixor.personal p
           JOIN civixor.proyectos o ON o.empresa_id = p.empresa_id
           WHERE p.empresa_id = %s AND p.id = %s AND p.activo
             AND o.id = %s AND o.estado NOT IN ('finalizado', 'cancelado')
           ON CONFLICT (empresa_id, proyecto_id, personal_id) DO UPDATE
           SET activa = true
           RETURNING proyecto_id, personal_id, activa, asignado_en""",
        (usuario["empresa_id"], personal_id, proyecto_id),
    ).fetchone()
    if asignacion is None:
        raise HTTPException(404, "No hay una persona y una obra disponibles para esa asignación.")
    return asignacion


@router.put("/{personal_id}")
def editar_persona(
    datos: Persona, personal_id: int = Path(gt=0, le=2**63 - 1),
    usuario=Depends(administracion), db=Depends(conexion),
):
    persona = db.execute(
        """UPDATE civixor.personal SET nombre_completo = %s, cargo = %s,
           correo = %s, telefono = %s WHERE empresa_id = %s AND id = %s
           RETURNING id, nombre_completo, cargo, correo, telefono, activo""",
        (datos.nombre_completo, datos.cargo, datos.correo, datos.telefono,
         usuario["empresa_id"], personal_id),
    ).fetchone()
    if persona is None:
        raise HTTPException(404, "Persona no disponible.")
    return persona


@router.get("/{personal_id}/obras")
def obras_de_persona(
    personal_id: int = Path(gt=0, le=2**63 - 1),
    usuario=Depends(usuario_actual), db=Depends(conexion),
):
    return db.execute(
        """SELECT o.id AS proyecto_id, o.nombre, o.estado, a.activa, a.asignado_en
           FROM civixor.asignaciones_personal a
           JOIN civixor.proyectos o ON (o.empresa_id, o.id) = (a.empresa_id, a.proyecto_id)
           WHERE a.empresa_id = %s AND a.personal_id = %s ORDER BY o.nombre, o.id""",
        (usuario["empresa_id"], personal_id),
    ).fetchall()


@router.delete("/{personal_id}/obras/{proyecto_id}", status_code=204)
def desasignar_persona(
    personal_id: int = Path(gt=0, le=2**63 - 1), proyecto_id: int = Path(gt=0, le=2**63 - 1),
    usuario=Depends(administracion), db=Depends(conexion),
):
    asignacion = db.execute(
        """UPDATE civixor.asignaciones_personal SET activa = false
           WHERE empresa_id = %s AND proyecto_id = %s AND personal_id = %s RETURNING personal_id""",
        (usuario["empresa_id"], proyecto_id, personal_id),
    ).fetchone()
    if asignacion is None:
        raise HTTPException(404, "Asignación no disponible.")
