"""Enumeraciones comunes del sistema."""

from enum import StrEnum


class Naturaleza(StrEnum):
    """Separación obligatoria entre hechos, estimaciones y predicciones (CLAUDE.md)."""

    HECHO = "hecho"
    """Publicado por una fuente primaria (presentación oficial, cierre, estadística oficial)."""
    ESTIMACION = "estimacion"
    """Dato de un tercero no auditado o con supuestos (consenso, empalme, PIT aproximado)."""
    PREDICCION = "prediccion"
    """Salida de los modelos del sistema."""


class QualityFlag(StrEnum):
    OK = "ok"
    IMPUTADO = "imputado"
    PIT_APROXIMADO = "pit_aproximado"
    EMPALMADO = "empalmado"
    CUARENTENA = "cuarentena"


class AssetClass(StrEnum):
    RENTA_VARIABLE = "renta_variable"
    BONOS_GOBIERNO = "bonos_gobierno"
    BONOS_INFLACION = "bonos_inflacion"
    ORO = "oro"
    LIQUIDEZ = "liquidez"
    TENDENCIA = "tendencia"
    CRIPTO = "cripto"


class InstrumentType(StrEnum):
    ETF = "etf"
    ETC = "etc"
    FONDO = "fondo"
    INDICE = "indice"
    LETRA = "letra"
    ACCION = "accion"
    ETP_CRIPTO = "etp_cripto"


class CorporateActionType(StrEnum):
    SPLIT = "split"
    CONTRASPLIT = "contrasplit"
    SCRIP = "scrip"
    """Ampliación liberada o split pequeño (ratio < 1,25): ajusta el precio como un split."""
    FUSION = "fusion"
    CIERRE = "cierre"
