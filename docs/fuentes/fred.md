# Fuente: FRED/ALFRED (Reserva Federal de St. Louis)

- **API**: `https://api.stlouisfed.org/fred/series/observations?series_id=…&realtime_start=1776-07-04&realtime_end=9999-12-31&file_type=json&api_key=…`.
- **Clave**: gratuita (fred.stlouisfed.org), en `FRED_API_KEY` del `.env`. Sin clave, la ingesta **se abstiene**
  (mensaje explícito) y la programación `fred_diario` de Dagster arranca en pausa. La clave se elimina de la URL,
  del manifiesto y de los logs, y no aparece en la representación del adaptador.
- **Licencia**: condiciones de uso de FRED; algunas series son de terceros con licencia propia (revisar antes de
  añadir series nuevas).
- **Código**: `src/inversion/providers/fred.py`; series en `config/series.yaml` (sección `fred`). Tabla:
  `macro_observation`: mensuales y trimestrales con `load_vintages`; diarias en modo histórico (ver abajo).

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
  (más de 120 días para mensuales y 200 para trimestrales), su publicación original se desconoce. Esa primera
  versión se fecha con fin de periodo + 45 o 100 días y se marca `pit_aproximado`; su valor es el revisado en esa
  fecha, no el original.
- La ingesta incremental filtra por fecha de **observación** (`observation_start` = última fecha − 730 días) y trae
  todos los vintages de esas observaciones.
- Si la fuente reescribe un vintage ya guardado (mismo `known_at`, otro valor), no se toca lo guardado y se registra
  un `quality_event` `vintage_reescrito` de severidad `warning`.
- Si la respuesta viene truncada (`count` mayor que el número de observaciones), no se carga nada.

## Series diarias (DTB3, DGS10): sin vintages

La API rechaza peticiones con más de **2.000 fechas de vintage** (error 400) y estas series tienen más de 5.000
(una por día hábil desde 2005). Trocear la ventana de tiempo real no es limpio: ALFRED recorta `realtime_start` al
inicio de la ventana y aparecerían versiones falsas en cada corte. Como además son tipos de mercado que casi no se
revisan, se piden **sin vintages** (valores actuales) y se cargan en el modo histórico del runner, igual que
Eurostat e INE:

- Carga inicial: `known_at` = observación + **4 días hábiles** a las 23:59 de St. Louis (o la descarga, si es
  antes), marca `pit_aproximado`.
- Cargas posteriores: `known_at` = instante de descarga, marca `ok`; una corrección es una versión nueva con
  `quality_event`.

Medición en ALFRED (DGS10, vintages 2019-03 a 2026-12, 1.938 datos): 1.845 se publicaron al día hábil siguiente,
87 a los 2, 4 a los 3 y 2 a los 4. Ninguno más tarde. Hubo 3 revisiones (dos de +0,01 puntos y un hueco rellenado).
El test de no-lookahead fija la regla.

## Estado

Validado contra la API real el 2026-12-02 (`uv run pytest -m live`) y cargado (`fred --full`):

| Serie | Filas (versiones) | Periodos | Desde | `pit_aproximado` |
|---|---:|---:|---|---:|
| CPI_US | 3.105 | 957 | 1947-01 | 302 |
| UNEMP_US | 2.199 | 945 | 1948-01 | 142 |
| INDPRO_US | 40.068 | 1.294 | 1919-01 | 92 |
| PAYROLLS_US | 13.694 | 1.054 | 1939-01 | 192 |
| FEDFUNDS_US | 923 | 869 | 1954-07 | 505 |
| GDP_REAL_US | 4.188 | 319 | 1947-Q1 | 177 |
| TBILL3M_US | 18.218 | 18.218 | 1954-01-04 | todas (diaria) |
| UST10Y_US | 16.212 | 16.212 | 1962-01-02 | todas (diaria) |

Segunda pasada: 0 filas nuevas. Ningún `known_at` posterior a su descarga. Contraste: paro de EE. UU. de abril de
2020 publicado como 14,7 % el 08-05-2020 y revisado después (14,8 / 14,7 / 14,9 / 14,8), como en la fuente.

**Ojo con el sesgo**: las filas `pit_aproximado` de las mensuales llevan el valor revisado, no el original. Un
backtest anterior a mediados de los 90 usa datos algo "mejores" que los que había en su momento.
