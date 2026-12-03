import os

import psycopg
from fastapi import HTTPException
from psycopg.rows import dict_row


def conexion():
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        raise HTTPException(503, "Configura DATABASE_URL.")
    conexion_db = None
    try:
        conexion_db = psycopg.connect(dsn, row_factory=dict_row, connect_timeout=5, autocommit=True)
        yield conexion_db
    except psycopg.OperationalError as error:
        raise HTTPException(503, "PostgreSQL no está disponible.") from error
    finally:
        if conexion_db is not None:
            conexion_db.close()
