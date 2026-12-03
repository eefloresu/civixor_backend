from datetime import date
from decimal import Decimal
from typing import Literal, Optional

from pydantic import AwareDatetime, BaseModel, ConfigDict, EmailStr, Field, model_validator


class DatosTexto(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class Registro(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nombre_completo: str = Field(min_length=1, max_length=150)
    empresa: str = Field(min_length=1, max_length=150)
    correo: EmailStr
    contrasena: str = Field(min_length=8, max_length=256)
    acepta_terminos: Literal[True]

    @model_validator(mode="after")
    def validar_nombres(self):
        self.nombre_completo = self.nombre_completo.strip()
        self.empresa = self.empresa.strip()
        if not self.nombre_completo or not self.empresa:
            raise ValueError("Indica el nombre de la persona y de la empresa.")
        return self


class Credenciales(BaseModel):
    model_config = ConfigDict(extra="forbid")
    correo: EmailStr
    contrasena: str = Field(min_length=1, max_length=256)


class Persona(DatosTexto):
    nombre_completo: str = Field(min_length=1, max_length=150)
    cargo: str = Field(min_length=1, max_length=100)
    correo: Optional[EmailStr] = None
    telefono: Optional[str] = Field(default=None, max_length=40)


class Proyecto(DatosTexto):
    nombre: str = Field(min_length=1, max_length=150)
    cliente: str = Field(min_length=1, max_length=150)
    ubicacion: str = Field(min_length=1, max_length=200)
    tipo_obra: str = Field(min_length=1, max_length=100)
    descripcion: Optional[str] = Field(default=None, max_length=2000)
    presupuesto: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
    fecha_inicio: date
    fecha_entrega_estimada: date

    @model_validator(mode="after")
    def validar_fechas(self):
        if self.fecha_entrega_estimada < self.fecha_inicio:
            raise ValueError("La entrega debe ser igual o posterior al inicio.")
        return self


class MarcaAsistencia(DatosTexto):
    estado: Literal["presente", "tarde", "ausente", "justificado"]
    entrada: Optional[AwareDatetime] = None
    salida: Optional[AwareDatetime] = None
    observacion: Optional[str] = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validar_marca(self):
        if self.estado in ("presente", "tarde"):
            if self.entrada is None:
                raise ValueError("Indica la hora de entrada.")
            if self.salida is not None and self.salida <= self.entrada:
                raise ValueError("La salida debe ser posterior a la entrada.")
        elif self.entrada is not None or self.salida is not None:
            raise ValueError("Este estado no admite horas de entrada o salida.")
        if self.estado == "justificado" and not self.observacion:
            raise ValueError("Indica el motivo de la justificación.")
        return self
