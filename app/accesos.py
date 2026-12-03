from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Path
from psycopg.errors import UniqueViolation
from pydantic import BaseModel, ConfigDict, EmailStr, Field

from .auth import password_hash, usuario_actual
from .db import conexion
from .operaciones import ID, Paginacion

router = APIRouter(prefix="/usuarios", tags=["Accesos"])


class Acceso(BaseModel):
    model_config = ConfigDict(extra="forbid")
    correo: EmailStr
    contrasena: str = Field(min_length=8, max_length=256)
    rol: Literal["gerente", "residente", "finanzas", "colaborador"]


def administrador(usuario=Depends(usuario_actual)):
    if usuario["rol"] != "administrador":
        raise HTTPException(403, "Solo un administrador puede gestionar accesos.")
    return usuario


@router.get("")
def listar(pagina=Depends(Paginacion), usuario=Depends(administrador), db=Depends(conexion)):
    return db.execute(
        """SELECT u.id, u.personal_id, p.nombre_completo, u.correo_acceso, u.rol, u.activo
           FROM civixor.usuarios u
           JOIN civixor.personal p ON (p.empresa_id, p.id) = (u.empresa_id, u.personal_id)
           WHERE u.empresa_id = %s ORDER BY p.nombre_completo, u.id LIMIT %s OFFSET %s""",
        (usuario["empresa_id"], *pagina.parametros),
    ).fetchall()


@router.post("/personal/{personal_id}", status_code=201)
def crear(datos: Acceso, personal_id: int = Path(gt=0, le=ID),
          usuario=Depends(administrador), db=Depends(conexion)):
    try:
        acceso = db.execute(
            """INSERT INTO civixor.usuarios (empresa_id, personal_id, correo_acceso, contrasena_hash, rol)
               SELECT empresa_id, id, %s, %s, %s FROM civixor.personal
               WHERE empresa_id = %s AND id = %s AND activo
               RETURNING id, personal_id, correo_acceso, rol, activo""",
            (datos.correo.lower(), password_hash.hash(datos.contrasena), datos.rol,
             usuario["empresa_id"], personal_id),
        ).fetchone()
    except UniqueViolation as error:
        raise HTTPException(409, "El correo o la persona ya tienen una cuenta.") from error
    if not acceso:
        raise HTTPException(404, "Persona no disponible.")
    return acceso


@router.delete("/{usuario_id}", status_code=204)
def desactivar(usuario_id: int = Path(gt=0, le=ID), usuario=Depends(administrador), db=Depends(conexion)):
    acceso = db.execute(
        """UPDATE civixor.usuarios SET activo = false
           WHERE empresa_id = %s AND id = %s AND rol <> 'administrador' RETURNING id""",
        (usuario["empresa_id"], usuario_id),
    ).fetchone()
    if not acceso:
        raise HTTPException(404, "Acceso no disponible.")
