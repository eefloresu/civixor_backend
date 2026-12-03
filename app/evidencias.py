import os
from pathlib import Path as Ruta
from typing import Optional
from datetime import date
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from fastapi.responses import FileResponse, Response
from psycopg.errors import ForeignKeyViolation
from starlette.concurrency import run_in_threadpool

from .auth import usuario_actual
from .db import conexion
from .operaciones import ID, Paginacion, obra_visible, validar_periodo

router = APIRouter(prefix="/proyectos/{proyecto_id}/evidencias", tags=["Evidencias"])
MAX_ARCHIVO = 10 * 1024 * 1024
FORMATOS = {
    "image/jpeg": b"\xff\xd8\xff",
    "image/png": b"\x89PNG\r\n\x1a\n",
    "application/pdf": b"%PDF-",
}


def directorio_evidencias():
    return Ruta(os.environ.get("EVIDENCIAS_DIR", "archivos_evidencias")).resolve()


@router.get("")
def listar(proyecto_id: int = Path(gt=0, le=ID), pagina=Depends(Paginacion),
           usuario=Depends(usuario_actual), db=Depends(conexion)):
    obra_visible(db, usuario, proyecto_id)
    return db.execute(
        """SELECT id, etapa_id, avance_id, nombre_archivo, tipo_mime, tamano_bytes,
                  descripcion, registrado_por, registrado_en
           FROM civixor.evidencias WHERE empresa_id = %s AND proyecto_id = %s
           ORDER BY id DESC LIMIT %s OFFSET %s""",
        (usuario["empresa_id"], proyecto_id, *pagina.parametros),
    ).fetchall()


galeria_router = APIRouter(tags=["Evidencias"])


@galeria_router.get("/evidencias")
def galeria(proyecto_id: Optional[int] = Query(default=None, gt=0, le=ID),
            desde: Optional[date] = None, hasta: Optional[date] = None,
            pagina=Depends(Paginacion), usuario=Depends(usuario_actual), db=Depends(conexion)):
    validar_periodo(desde, hasta)
    return db.execute(
        """SELECT e.id, e.proyecto_id, e.nombre_archivo, e.descripcion, e.tipo_mime,
                  e.registrado_en, o.nombre AS obra
           FROM civixor.evidencias e
           JOIN civixor.proyectos o ON (o.empresa_id, o.id) = (e.empresa_id, e.proyecto_id)
           WHERE e.empresa_id = %s AND e.proyecto_id = coalesce(%s, e.proyecto_id)
             AND (e.registrado_en AT TIME ZONE 'America/Tegucigalpa')::date
                 BETWEEN coalesce(%s, '-infinity'::date) AND coalesce(%s, 'infinity'::date)
             AND (%s <> 'residente' OR o.responsable_id = %s OR EXISTS (
                 SELECT 1 FROM civixor.asignaciones_personal a
                 WHERE (a.empresa_id, a.proyecto_id) = (o.empresa_id, o.id)
                   AND a.personal_id = %s AND a.activa
             ))
           ORDER BY e.registrado_en DESC, e.id DESC LIMIT %s OFFSET %s""",
        (usuario["empresa_id"], proyecto_id, desde, hasta, usuario["rol"],
         usuario["personal_id"], usuario["personal_id"], *pagina.parametros),
    ).fetchall()


def guardar(db, usuario, proyecto_id, etapa_id, avance_id, nombre, descripcion, mime, contenido):
    obra_visible(db, usuario, proyecto_id, escritura=True)
    try:
        return db.execute(
            """INSERT INTO civixor.evidencias
               (empresa_id, proyecto_id, etapa_id, avance_id, nombre_archivo, contenido,
                tipo_mime, tamano_bytes, descripcion, registrado_por)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
               RETURNING id, etapa_id, avance_id, nombre_archivo, tipo_mime, tamano_bytes,
                         descripcion, registrado_por, registrado_en""",
            (usuario["empresa_id"], proyecto_id, etapa_id, avance_id, nombre, bytes(contenido),
             mime, len(contenido), descripcion, usuario["id"]),
        ).fetchone()
    except ForeignKeyViolation as error:
        raise HTTPException(404, "La etapa o el avance no pertenecen a esta obra.") from error


@router.post("", status_code=201, openapi_extra={"requestBody": {
    "required": True, "content": {
        mime: {"schema": {"type": "string", "format": "binary"}} for mime in FORMATOS
    },
}})
async def subir(request: Request, proyecto_id: int = Path(gt=0, le=ID),
                etapa_id: int = Query(gt=0, le=ID), nombre_archivo: str = Query(min_length=1, max_length=200),
                avance_id: Optional[int] = Query(default=None, gt=0, le=ID),
                descripcion: Optional[str] = Query(default=None, max_length=500),
                usuario=Depends(usuario_actual), db=Depends(conexion)):
    if usuario["rol"] not in ("administrador", "gerente", "residente"):
        raise HTTPException(403, "Tu rol no permite subir evidencias.")
    mime = request.headers.get("content-type", "").split(";", 1)[0].lower().strip()
    if mime not in FORMATOS:
        raise HTTPException(415, "Sube un archivo JPG, PNG o PDF.")
    nombre = nombre_archivo.strip()
    if not nombre or any(c in nombre for c in ("/", "\\", "\x00", "\r", "\n")):
        raise HTTPException(422, "El nombre del archivo no es válido.")
    contenido = bytearray()
    async for bloque in request.stream():
        if len(contenido) + len(bloque) > MAX_ARCHIVO:
            raise HTTPException(413, "El archivo supera los 10 MiB.")
        contenido.extend(bloque)
    if not contenido.startswith(FORMATOS[mime]):
        raise HTTPException(415, "El contenido del archivo no coincide con el formato indicado.")
    return await run_in_threadpool(
        guardar, db, usuario, proyecto_id, etapa_id, avance_id, nombre, descripcion, mime, contenido,
    )


@router.get("/{evidencia_id}/archivo")
def descargar(proyecto_id: int = Path(gt=0, le=ID), evidencia_id: int = Path(gt=0, le=ID),
              usuario=Depends(usuario_actual), db=Depends(conexion)):
    obra_visible(db, usuario, proyecto_id)
    evidencia = db.execute(
        """SELECT ruta_archivo, nombre_archivo, tipo_mime, contenido FROM civixor.evidencias
           WHERE empresa_id = %s AND proyecto_id = %s AND id = %s""",
        (usuario["empresa_id"], proyecto_id, evidencia_id),
    ).fetchone()
    if not evidencia:
        raise HTTPException(404, "Evidencia no disponible.")
    headers = {"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"}
    if evidencia["contenido"] is not None:
        nombre = quote(evidencia["nombre_archivo"], safe="")
        headers["Content-Disposition"] = f"attachment; filename*=UTF-8''{nombre}"
        return Response(bytes(evidencia["contenido"]), media_type=evidencia["tipo_mime"], headers=headers)
    if not evidencia["ruta_archivo"]:
        raise HTTPException(404, "Archivo no disponible.")
    carpeta = directorio_evidencias()
    ruta = (carpeta / evidencia["ruta_archivo"]).resolve()
    if ruta.parent != carpeta or not ruta.is_file():
        raise HTTPException(404, "Archivo no disponible.")
    return FileResponse(ruta, filename=evidencia["nombre_archivo"], media_type=evidencia["tipo_mime"],
                        headers=headers)
