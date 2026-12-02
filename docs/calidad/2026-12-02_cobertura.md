# Informe de cobertura preliminar — 2026-12-02

Generado con `uv run python -m inversion.quality.report`. Versiones = filas / fechas (> 1 indica correcciones registradas). Huecos frente a los días hábiles TARGET (series diarias) o frente a meses y trimestres consecutivos (estadísticas).

| Fuente | Tabla | Serie | Desde | Hasta | Fechas | Filas | Marcas | Huecos | Primeros huecos |
|---|---|---|---|---|---|---|---|---|---|
| bde | yield_curve | ES_LETRAS_MARGINAL | 1987-06-26 | 2026-11-13 | 1045 | 1710 | ok: 1710 | 0 |  |
| ecb | fx_rate_daily | EURCHF | 1999-01-04 | 2026-12-01 | 7148 | 7148 | ok: 7148 | 13 | 1999-12-31, 2000-04-21, 2000-04-24, 2000-05-01, 2000-12-25 |
| ecb | fx_rate_daily | EURGBP | 1999-01-04 | 2026-12-01 | 7148 | 7148 | ok: 7148 | 13 | 1999-12-31, 2000-04-21, 2000-04-24, 2000-05-01, 2000-12-25 |
| ecb | fx_rate_daily | EURJPY | 1999-01-04 | 2026-12-01 | 7148 | 7148 | ok: 7148 | 13 | 1999-12-31, 2000-04-21, 2000-04-24, 2000-05-01, 2000-12-25 |
| ecb | fx_rate_daily | EURUSD | 1999-01-04 | 2026-12-01 | 7148 | 7148 | ok: 7148 | 13 | 1999-12-31, 2000-04-21, 2000-04-24, 2000-05-01, 2000-12-25 |
| ecb | risk_free_rate | EONIA | 1999-01-04 | 2019-09-30 | 5311 | 5311 | ok: 5311 | 13 | 1999-12-31, 2000-04-21, 2000-04-24, 2000-05-01, 2000-12-25 |
| ecb | risk_free_rate | ESTR | 2019-10-01 | 2026-12-01 | 1837 | 1837 | ok: 1837 | 0 |  |
| ecb | yield_curve | EA_AAA | 2004-09-06 | 2026-11-30 | 5685 | 56850 | ok: 56850 | 10 | 2015-12-24, 2015-12-31, 2018-12-24, 2018-12-31, 2019-12-24 |
| ecb | yield_curve | EA_ALL | 2004-09-06 | 2026-11-30 | 5685 | 56850 | ok: 56850 | 10 | 2015-12-24, 2015-12-31, 2018-12-24, 2018-12-31, 2019-12-24 |
| eurostat | macro_observation | GDP_QOQ_EA | 1995-04-01 | 2026-07-01 | 126 | 126 | pit_aproximado: 126 | 0 |  |
| eurostat | macro_observation | GDP_QOQ_ES | 1995-04-01 | 2026-07-01 | 126 | 126 | pit_aproximado: 126 | 0 |  |
| eurostat | macro_observation | HICP_EA | 1996-01-01 | 2026-11-01 | 371 | 371 | pit_aproximado: 371 | 0 |  |
| eurostat | macro_observation | HICP_ES | 1996-01-01 | 2026-11-01 | 371 | 371 | pit_aproximado: 371 | 0 |  |
| eurostat | macro_observation | UNEMP_EA | 2000-01-01 | 2026-10-01 | 322 | 322 | pit_aproximado: 322 | 0 |  |
| eurostat | macro_observation | UNEMP_ES | 1998-01-01 | 2026-10-01 | 346 | 346 | pit_aproximado: 346 | 0 |  |
| ine | macro_observation | CPI_ES | 2002-01-01 | 2026-10-01 | 298 | 298 | pit_aproximado: 298 | 0 |  |
| ine | macro_observation | CPI_YOY_ES | 1962-01-01 | 2026-11-01 | 779 | 779 | pit_aproximado: 779 | 0 |  |

**Notas**
- Antes de 2002 el calendario TARGET no está implementado: los festivos de esos años cuentan como huecos en las series diarias (no son datos perdidos).
- `pit_aproximado`: carga histórica sin vintages (Eurostat, INE); ver `docs/fuentes/`.

**Lectura (revisada a mano el 2026-12-02)**
- Tipos de cambio y EONIA: los 13 huecos son festivos de 1999-2001. Desde 2002 no falta ningún día hábil TARGET.
- €STR: completo.
- Curvas: 9 de los 10 huecos son 24 o 31 de diciembre (el BCE no calcula curvas esos días). El 14-12-2021 falta
  también en la API del BCE (comprobado): es un hueco de la fuente. Las variables que usen curvas deben tomar el
  último dato disponible en la fecha, sin rellenar hacia delante más de un día hábil sin marcarlo.
- Estadísticas (Eurostat, INE): sin huecos; el PIB empieza en 1995-T2 porque la variación trimestral necesita el
  trimestre anterior.
- Letras (BdE): fechas de emisión irregulares, sin cálculo de huecos. El plazo de 18 meses dejó de emitirse en 2013.
