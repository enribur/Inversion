# Fuente: Instituto Nacional de Estadística (INE)

- **API**: Tempus3, `https://servicios.ine.es/wstempus/js/ES/DATOS_SERIE/<código>?date=AAAAMMDD:AAAAMMDD&tip=A`, sin clave.
- **Licencia**: reutilización libre citando la fuente (aviso legal del INE).
- **Código**: `src/inversion/providers/ine.py`; series en `config/series.yaml` (sección `ine`). Tabla: `macro_observation`.

## Series

| Código | Serie del INE | Unidad | Desde | Regla histórica |
|---|---|---|---|---|
| `CPI_ES` | `IPC290751` (Nacional. Índice general. Índice) | índice 2025 = 100 | 2002-01 | fin de mes + 17 días (23:00 Madrid) |
| `CPI_YOY_ES` | `IPC290750` (Nacional. Índice general. Variación anual) | % | 1962-01 | fin de mes + 17 días |

**Cambio de base de 2026**: las series de base 2021 (p. ej., `IPC251852`) terminan en diciembre de 2025. Las vigentes
(base 2025, ECOICOP v2) están en la tabla 76125 del INE.

## `known_at` y vintages

Igual que Eurostat (`docs/fuentes/eurostat.md`): carga histórica `pit_aproximado` con
`known_at = min(fin de mes + 17 días, descarga)`. Después, el instante de descarga.

**Naturaleza**: solo `T3_TipoDato = Definitivo` es `hecho`. `Avance` (el indicador adelantado de fin de mes) y
`Provisional` son `estimacion`; cuando llega el definitivo, se registra como corrección.

## Supuestos y límites

- El IPC definitivo se publica normalmente entre los días 12 y 15 del mes siguiente; el margen hasta el 17 cubre
  retrasos por festivos. Los avances históricos no se conservan: la carga histórica solo tiene definitivos.
