from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from . import accesos, asistencia, auth, compras, evidencias, inventario, obras, personal, planes, proyectos, reportes

app = FastAPI(title="Civixor API", version="0.2.0")
for router in (
    auth.router, personal.router, proyectos.router, asistencia.router, obras.router,
    compras.router, inventario.router, evidencias.router, evidencias.galeria_router, reportes.router, planes.router, accesos.router,
):
    app.include_router(router, prefix="/api/v1")


@app.exception_handler(RequestValidationError)
async def solicitud_invalida(request: Request, error: RequestValidationError):
    return JSONResponse(
        status_code=422,
        content={"detail": [
            {"loc": item["loc"], "msg": item["msg"], "type": item["type"]}
            for item in error.errors()
        ]},
    )


@app.get("/salud", tags=["Sistema"])
def salud():
    return {"estado": "ok"}
