import os
from datetime import datetime, timedelta, timezone
from typing import Optional

import jwt
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from psycopg.errors import UniqueViolation
from pwdlib import PasswordHash

from .db import conexion
from .modelos import Credenciales, Registro

router = APIRouter(prefix="/auth", tags=["Autenticación"])
bearer = HTTPBearer(auto_error=False)
password_hash = PasswordHash.recommended()
hash_sustituto = password_hash.hash("verificacion-de-cuenta-inexistente")


def secreto_jwt():
    secreto = os.environ.get("JWT_SECRET", "")
    if len(secreto.encode()) < 32:
        raise HTTPException(503, "Configura JWT_SECRET con al menos 32 bytes.")
    return secreto


def acceso_invalido():
    return HTTPException(401, "Credenciales inválidas.", headers={"WWW-Authenticate": "Bearer"})


@router.post("/registro", status_code=201)
def registrar(datos: Registro, db=Depends(conexion)):
    correo = datos.correo.lower()
    hash_generado = password_hash.hash(datos.contrasena)
    try:
        with db.transaction():
            empresa = db.execute(
                "INSERT INTO civixor.empresas (nombre) VALUES (%s) RETURNING id",
                (datos.empresa,),
            ).fetchone()
            persona = db.execute(
                """INSERT INTO civixor.personal (empresa_id, nombre_completo, cargo, correo)
                   VALUES (%s, %s, 'Administrador', %s) RETURNING id""",
                (empresa["id"], datos.nombre_completo, correo),
            ).fetchone()
            return db.execute(
                """INSERT INTO civixor.usuarios
                   (empresa_id, personal_id, correo_acceso, contrasena_hash, rol, terminos_aceptados_en)
                   VALUES (%s, %s, %s, %s, 'administrador', now())
                   RETURNING id, empresa_id, personal_id, correo_acceso, rol""",
                (empresa["id"], persona["id"], correo, hash_generado),
            ).fetchone()
    except UniqueViolation as error:
        if error.diag.constraint_name != "usuarios_correo_acceso_idx":
            raise
        raise HTTPException(409, "El correo ya tiene una cuenta.") from error


@router.post("/login")
def login(datos: Credenciales, db=Depends(conexion)):
    secreto = secreto_jwt()
    usuario = db.execute(
        """SELECT u.id, u.contrasena_hash
           FROM civixor.usuarios u
           JOIN civixor.personal p ON (p.empresa_id, p.id) = (u.empresa_id, u.personal_id)
           WHERE lower(u.correo_acceso) = %s AND u.activo AND p.activo""",
        (datos.correo.lower(),),
    ).fetchone()
    hash_guardado = usuario["contrasena_hash"] if usuario else hash_sustituto
    if not password_hash.verify(datos.contrasena, hash_guardado) or not usuario:
        raise acceso_invalido()
    expira = datetime.now(timezone.utc) + timedelta(minutes=60)
    token = jwt.encode({"sub": str(usuario["id"]), "exp": expira}, secreto, algorithm="HS256")
    return {"access_token": token, "token_type": "bearer", "expires_in": 3600}


def usuario_actual(
    credenciales: Optional[HTTPAuthorizationCredentials] = Depends(bearer),
    db=Depends(conexion),
):
    if credenciales is None:
        raise acceso_invalido()
    try:
        claims = jwt.decode(
            credenciales.credentials, secreto_jwt(), algorithms=["HS256"],
            options={"require": ["sub", "exp"]},
        )
        usuario_id = int(claims["sub"])
    except (jwt.InvalidTokenError, ValueError) as error:
        raise acceso_invalido() from error
    usuario = db.execute(
        """SELECT u.id, u.empresa_id, u.personal_id, u.rol
           FROM civixor.usuarios u
           JOIN civixor.personal p ON (p.empresa_id, p.id) = (u.empresa_id, u.personal_id)
           WHERE u.id = %s AND u.activo AND p.activo""",
        (usuario_id,),
    ).fetchone()
    if usuario is None:
        raise acceso_invalido()
    return usuario


def administracion(usuario=Depends(usuario_actual)):
    if usuario["rol"] not in ("administrador", "gerente"):
        raise HTTPException(403, "Se requiere un rol de administración o gerencia.")
    return usuario


@router.get("/yo")
def perfil(usuario=Depends(usuario_actual)):
    return usuario
