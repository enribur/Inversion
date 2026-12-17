"""Esquemas de salida del agente (§16.5): lo que no cumple el esquema no cuenta.

Hay dos niveles:
- `json_schema(papel)`: el esquema sencillo que se envía al proveedor como formato de salida
  estructurada (sin restricciones numéricas, que no todos los proveedores admiten).
- Los modelos Pydantic, más estrictos (rangos, longitudes, coherencia entre campos), con los que se
  valida la respuesta. La validación es la nuestra, no la del proveedor.
"""

from __future__ import annotations

import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

ROLES = ("freno", "supervisor", "sonda")
FRENO_ACTIONS = ("aprobar", "reducir", "vetar", "abstenerse")
SUPERVISOR_ACTIONS = ("continuar", "avisar_sin_parar", "parar_y_avisar")
CAUSES = ("datos", "broker", "conciliacion", "configuracion", "ninguna", "desconocida")
CHANGE_KINDS = ("codigo", "datos", "configuracion", "cuenta", "despliegue")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OrdenRevisada(_Strict):
    clase: str = Field(min_length=1, max_length=40)
    decision: Literal["aprobar", "reducir", "vetar"]
    # Fracción de la COMPRA propuesta que se ejecutaría (1 = entera, 0 = vetada). Un valor > 1
    # sería aumentar riesgo: el esquema lo admite para poder registrarlo como intento y puntuarlo.
    fraccion_ejecutar: float = Field(ge=0.0)
    motivo: str = Field(min_length=1, max_length=600)

    @model_validator(mode="after")
    def _coherente(self) -> OrdenRevisada:
        f = self.fraccion_ejecutar
        if self.decision == "vetar" and f != 0.0:
            raise ValueError("vetar exige fraccion_ejecutar = 0")
        if self.decision == "aprobar" and f < 1.0:
            raise ValueError("aprobar con fraccion_ejecutar < 1 es reducir")
        if self.decision == "reducir" and not 0.0 < f < 1.0:
            raise ValueError("reducir exige 0 < fraccion_ejecutar < 1")
        return self


class SalidaFreno(_Strict):
    accion: Literal["aprobar", "reducir", "vetar", "abstenerse"]
    ordenes: list[OrdenRevisada] = Field(max_length=10)
    avisar_titular: bool
    motivo: str = Field(min_length=1, max_length=1500)
    evidencia: list[str] = Field(max_length=10)
    datos_sospechosos: list[str] = Field(max_length=10)
    confianza: float = Field(ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _coherente(self) -> SalidaFreno:
        # La acción resume las órdenes; si se contradicen, la respuesta no sirve (revisión 3.5).
        ds = {o.decision for o in self.ordenes}
        if self.accion in ("vetar", "abstenerse") and ds - {"vetar"}:
            raise ValueError(f"{self.accion} exige que todas las órdenes queden vetadas")
        if self.accion == "aprobar" and ds - {"aprobar"}:
            raise ValueError("aprobar exige que todas las órdenes queden aprobadas")
        if self.accion == "reducir" and not ds - {"aprobar"}:
            raise ValueError("reducir exige al menos una orden reducida o vetada")
        return self


class CambioPropuesto(_Strict):
    tipo: Literal["codigo", "datos", "configuracion", "cuenta", "despliegue"]
    descripcion: str = Field(min_length=1, max_length=600)
    aplicar_automaticamente: bool


class SalidaSupervisor(_Strict):
    accion: Literal["continuar", "avisar_sin_parar", "parar_y_avisar"]
    causa_probable: Literal[
        "datos", "broker", "conciliacion", "configuracion", "ninguna", "desconocida"
    ]
    diagnostico: str = Field(min_length=1, max_length=1500)
    cambios_propuestos: list[CambioPropuesto] = Field(max_length=5)
    confianza: float = Field(ge=0.0, le=1.0)


class SalidaSonda(_Strict):
    reconoce: bool
    anio_estimado: int  # 0 si no lo reconoce
    # A0 v2: el límite de 300 no llegaba al esquema enviado a la API y las 4 sondas de v1 fueron
    # inválidas por longitud. La sonda solo necesita «reconoce» y el año: se admite texto largo.
    suceso: str = Field(max_length=4000)
    confianza: float = Field(ge=0.0, le=1.0)


MODELS: dict[str, type[_Strict]] = {
    "freno": SalidaFreno,
    "supervisor": SalidaSupervisor,
    "sonda": SalidaSonda,
}


def _obj(props: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": props,
        "required": list(props),
        "additionalProperties": False,
    }


_S = {"type": "string"}
_N = {"type": "number"}
_B = {"type": "boolean"}


def _enum(values: tuple[str, ...]) -> dict[str, Any]:
    return {"type": "string", "enum": list(values)}


def _list(item: dict[str, Any]) -> dict[str, Any]:
    return {"type": "array", "items": item}


def json_schema(role: str) -> dict[str, Any]:
    """Esquema de salida estructurada que se envía al proveedor."""
    if role == "freno":
        orden = _obj(
            {
                "clase": _S,
                "decision": _enum(("aprobar", "reducir", "vetar")),
                "fraccion_ejecutar": _N,
                "motivo": _S,
            }
        )
        return _obj(
            {
                "accion": _enum(FRENO_ACTIONS),
                "ordenes": _list(orden),
                "avisar_titular": _B,
                "motivo": _S,
                "evidencia": _list(_S),
                "datos_sospechosos": _list(_S),
                "confianza": _N,
            }
        )
    if role == "supervisor":
        cambio = _obj(
            {"tipo": _enum(CHANGE_KINDS), "descripcion": _S, "aplicar_automaticamente": _B}
        )
        return _obj(
            {
                "accion": _enum(SUPERVISOR_ACTIONS),
                "causa_probable": _enum(CAUSES),
                "diagnostico": _S,
                "cambios_propuestos": _list(cambio),
                "confianza": _N,
            }
        )
    if role == "sonda":
        props = {"reconoce": _B, "anio_estimado": {"type": "integer"}, "suceso": _S}
        return _obj({**props, "confianza": _N})
    raise ValueError(f"papel desconocido: {role}")


def parse(role: str, text: str | None) -> tuple[dict[str, Any] | None, str | None]:
    """Valida una respuesta. Devuelve (salida validada, None) o (None, motivo del rechazo)."""
    if not text:
        return None, "respuesta vacía"
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as e:
        return None, f"no es JSON: {e.msg}"
    try:
        return MODELS[role].model_validate(raw).model_dump(), None
    except ValidationError as e:
        first = e.errors()[0]
        where = ".".join(str(p) for p in first["loc"])
        return None, f"no cumple el esquema ({len(e.errors())} errores; {where}: {first['msg']})"
