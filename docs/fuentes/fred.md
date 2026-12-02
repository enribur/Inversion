# Fuente: FRED/ALFRED (Reserva Federal de St. Louis)

- **API**: `https://api.stlouisfed.org/fred/series/observations?series_id=…&realtime_start=1776-07-04&realtime_end=9999-12-31&file_type=json&api_key=…`.
- **Clave**: gratuita (fred.stlouisfed.org), en `FRED_API_KEY` del `.env`. Sin clave, la ingesta **se abstiene**
  (mensaje explícito) y la programación `fred_diario` de Dagster arranca en pausa. La clave se elimina de la URL,
  del manifiesto y de los logs, y no aparece en la representación del adaptador.
- **Licencia**: condiciones de uso de FRED; algunas series son de terceros con licencia propia (revisar antes de
  añadir series nuevas).
- **Código**: `src/inversion/providers/fred.py`; series en `config/series.yaml` (sección `fred`). Tabla:
  `macro_observation`, cargada con `load_vintages`.

## Series

`CPI_US` (CPIAUCSL), `UNEMP_US` (UNRATE), `INDPRO_US` (INDPRO), `PAYROLLS_US` (PAYEMS), `FEDFUNDS_US` (FEDFUNDS),
`GDP_REAL_US` (GDPC1, trimestral), `TBILL3M_US` (DTB3, diaria) y `UST10Y_US` (DGS10, diaria).

## Vintages y `known_at`

- Se piden todos los vintages de ALFRED. Cada fila (observación + periodo de validez en tiempo real) es una
  versión con `known_at` = `realtime_start` a las 23:59 de St. Louis. Es conservador: la mayoría de las
  publicaciones de EE. UU. salen a las 08:30-10:00 ET.
- Un vintage cuyo `known_at` todavía no ha llegado en el momento de la descarga se deja para la siguiente descarga
  (recortarlo rompería la idempotencia).
- **Historia anterior a ALFRED**: cuando la primera versión de una observación aparece mucho después del periodo
  (más de 10 días para diarias, 120 para mensuales y 200 para trimestrales), su publicación original se desconoce.
  Esa primera versión se fecha con fin de periodo + 3, 45 o 100 días y se marca `pit_aproximado`; su valor es el
  revisado en esa fecha, no el original.
- La ingesta incremental filtra por fecha de **observación** (`observation_start` = última fecha − 730 días) y trae
  todos los vintages de esas observaciones.
- Si la fuente reescribe un vintage ya guardado (mismo `known_at`, otro valor), no se toca lo guardado y se registra
  un `quality_event` `vintage_reescrito` de severidad `warning`.
- Si la respuesta viene truncada (`count` mayor que el número de observaciones), no se carga nada.

## Estado

Código y tests con fixtures sintéticas listos (2026-12-02). **Falta validarlo contra la API real** cuando esté la
clave: `uv run pytest -m live` y `uv run python -m inversion.ingest.cli fred --full`.
