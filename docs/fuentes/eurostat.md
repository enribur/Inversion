# Fuente: Eurostat

- **API**: SDMX 2.1, `https://ec.europa.eu/eurostat/api/dissemination/sdmx/2.1/data/<dataset>/<clave>?format=SDMX-CSV&startPeriod=…`, sin clave.
- **Licencia**: reutilización libre citando la fuente (política de copyright de la Comisión Europea).
- **Código**: `src/inversion/providers/eurostat.py`; series en `config/series.yaml` (sección `eurostat`). Tabla: `macro_observation`.

## Series

| Código | Dataset y clave | Unidad | Desde | Regla histórica |
|---|---|---|---|---|
| `HICP_EA`, `HICP_ES` | `prc_hicp_minr` · `M.I25.TOTAL.{EA,ES}` | índice 2025 = 100 | 1996-01 | fin de mes + 25 días (23:00 Fráncfort) |
| `UNEMP_EA`, `UNEMP_ES` | `une_rt_m` · `M.SA.TOTAL.PC_ACT.T.{EA21,ES}` | % de población activa, desestacionalizado | 1998-01 (EA21 desde 2000-01) | fin de mes + 40 días |
| `GDP_QOQ_EA`, `GDP_QOQ_ES` | `namq_10_gdp` · `Q.CLV_PCH_PRE.SCA.B1GQ.{EA21,ES}` | % trimestral, volumen encadenado, desestacionalizado | 1995-Q2 | fin de trimestre + 75 días |

**Cambios de 2026 detectados al implementar**:
- Eurostat pasó el IPCA a la clasificación COICOP 2018. `prc_hicp_midx` deja de actualizarse en diciembre de 2025;
  la serie vigente es `prc_hicp_minr` (dimensión `coicop18`, total `TOTAL`, base 2025 = 100), con historia desde 1996.
- Con la entrada de Bulgaria (2026), el paro y el PIB usan `EA21` (composición fija actual, recalculada hacia atrás).
  `EA20` ya no se acepta en `une_rt_m`. El IPCA usa `EA` (composición cambiante).
- Si la zona euro vuelve a ampliarse, hay que cambiar la clave en `config/series.yaml` (la API rechaza la antigua y el
  adaptador falla de forma visible, sin cargar nada).

## `known_at` y vintages

Eurostat no conserva las versiones anteriores de sus datos en esta API:
1. **Carga histórica** (serie vacía): `known_at = min(fin de periodo + retraso, instante de descarga)`, con la marca
   `pit_aproximado`. El retraso es una cota conservadora del calendario de publicación. Los valores son los
   **revisados de hoy**, no los publicados en su momento; afecta sobre todo al PIB.
2. **Ingesta diaria** (serie con datos): un dato nuevo o corregido toma `known_at` = instante de descarga (cota exacta)
   y la marca `ok`. Desde el 02-12-2026 la base acumula sus propios vintages.

**Naturaleza**: las marcas `e` (estimado), `p` (provisional) y `f` (previsión) se cargan como `estimacion`. El resto
de marcas (p. ej., `b`, ruptura de serie) quedan en `quality_note`.

## Supuestos y límites

- Los retrasos se fijaron con el calendario habitual de publicación y holgura. Si una variable depende de la fecha
  exacta de publicación, la carga histórica no sirve: hay que usar solo datos a partir de la ingesta diaria o el
  vintage de ALFRED, cuando exista.
- El IPCA adelantado (flash) del último mes aparece con la marca `e` y se sustituye por el definitivo como corrección.
