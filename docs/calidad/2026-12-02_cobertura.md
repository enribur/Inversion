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
| ecb | yield_curve | EA_AAA | 2004-09-06 | 2026-12-01 | 5686 | 56860 | ok: 56860 | 10 | 2015-12-24, 2015-12-31, 2018-12-24, 2018-12-31, 2019-12-24 |
| ecb | yield_curve | EA_ALL | 2004-09-06 | 2026-12-01 | 5686 | 56860 | ok: 56860 | 10 | 2015-12-24, 2015-12-31, 2018-12-24, 2018-12-31, 2019-12-24 |
| eodhd | index_level_daily | DAX | 1980-01-02 | 2026-12-01 | 11850 | 11850 | ok: 11850 | 0 |  |
| eodhd | index_level_daily | EUROSTOXX50 | 1986-12-31 | 2026-12-01 | 10275 | 10275 | ok: 10275 | 0 |  |
| eodhd | index_level_daily | IBEX35 | 1991-09-06 | 2026-12-01 | 8927 | 8927 | ok: 8927 | 0 |  |
| eodhd | index_level_daily | SP500 | 1927-12-30 | 2026-12-01 | 24847 | 24847 | ok: 24847 | 0 |  |
| eurostat | macro_observation | GDP_QOQ_EA | 1995-04-01 | 2026-07-01 | 126 | 126 | pit_aproximado: 126 | 0 |  |
| eurostat | macro_observation | GDP_QOQ_ES | 1995-04-01 | 2026-07-01 | 126 | 126 | pit_aproximado: 126 | 0 |  |
| eurostat | macro_observation | HICP_EA | 1996-01-01 | 2026-11-01 | 371 | 371 | pit_aproximado: 371 | 0 |  |
| eurostat | macro_observation | HICP_ES | 1996-01-01 | 2026-11-01 | 371 | 371 | pit_aproximado: 371 | 0 |  |
| eurostat | macro_observation | UNEMP_EA | 2000-01-01 | 2026-10-01 | 322 | 322 | pit_aproximado: 322 | 0 |  |
| eurostat | macro_observation | UNEMP_ES | 1998-01-01 | 2026-10-01 | 346 | 346 | pit_aproximado: 346 | 0 |  |
| fred | macro_observation | CPI_US | 1947-01-01 | 2026-10-01 | 957 | 3105 | ok: 2803, pit_aproximado: 302 | 1 | 2025-10-01 |
| fred | macro_observation | FEDFUNDS_US | 1954-07-01 | 2026-11-01 | 869 | 923 | ok: 418, pit_aproximado: 505 | 0 |  |
| fred | macro_observation | GDP_REAL_US | 1947-01-01 | 2026-07-01 | 319 | 4188 | ok: 4011, pit_aproximado: 177 | 0 |  |
| fred | macro_observation | INDPRO_US | 1919-01-01 | 2026-10-01 | 1294 | 40068 | ok: 39976, pit_aproximado: 92 | 0 |  |
| fred | macro_observation | PAYROLLS_US | 1939-01-01 | 2026-10-01 | 1054 | 13694 | ok: 13502, pit_aproximado: 192 | 0 |  |
| fred | macro_observation | TBILL3M_US | 1954-01-04 | 2026-11-30 | 18218 | 18218 | pit_aproximado: 18218 | 0 |  |
| fred | macro_observation | UNEMP_US | 1948-01-01 | 2026-10-01 | 945 | 2199 | ok: 2057, pit_aproximado: 142 | 1 | 2025-10-01 |
| fred | macro_observation | UST10Y_US | 1962-01-02 | 2026-11-30 | 16212 | 16212 | pit_aproximado: 16212 | 0 |  |
| ine | macro_observation | CPI_ES | 2002-01-01 | 2026-10-01 | 298 | 298 | pit_aproximado: 298 | 0 |  |
| ine | macro_observation | CPI_YOY_ES | 1962-01-01 | 2026-11-01 | 779 | 779 | pit_aproximado: 779 | 0 |  |

**Notas**
- Antes de 2002 el calendario TARGET no está implementado: los festivos de esos años cuentan como huecos en las series diarias (no son datos perdidos).
- `pit_aproximado`: carga histórica sin vintages (Eurostat, INE); ver `docs/fuentes/`.
- Índices: sin cálculo de huecos hasta tener el calendario de cada bolsa (hito 0.8).

## EODHD: instrumentos por bolsa, tipo y estado

Cuarentena = filas sin negociación (volumen 0 y O = H = L = C). Cierre = deslistados con fecha de última sesión deducida de los precios.

| Bolsa | Tipo | Estado | Instrumentos | Con precios | % | Primer precio | Mediana del primer precio | Filas de precio | % cuarentena | Con dividendos | Con splits | Con cierre |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| AS | etc | activo | 1 | 1 | 100 | 2017-02-02 | 2017-02-02 | 2515 | 26.9 | 0 | 0 | 0 |
| AS | etf | activo | 401 | 401 | 100 | 2001-01-16 | 2021-02-18 | 783908 | 6.8 | 163 | 2 | 0 |
| AS | etf | deslistado | 86 | 85 | 99 | 2001-01-16 | 2014-05-19 | 110658 | 8.9 | 15 | 1 | 84 |
| BR | etf | activo | 1 | 1 | 100 | 2002-10-02 | 2002-10-02 | 6156 | 0.4 | 1 | 0 | 0 |
| BR | etf | deslistado | 5 | 5 | 100 | 1998-12-01 | 2010-01-04 | 10642 | 15.0 | 1 | 0 | 5 |
| LS | etf | deslistado | 16 | 16 | 100 | 2010-09-08 | 2014-10-28 | 24132 | 16.1 | 2 | 0 | 16 |
| LSE | etc | activo | 20 | 20 | 100 | 2007-11-12 | 2011-04-18 | 60585 | 13.3 | 0 | 1 | 0 |
| LSE | etc | deslistado | 85 | 85 | 100 | 2006-10-11 | 2008-03-13 | 106451 | 40.6 | 0 | 0 | 85 |
| LSE | etf | activo | 3416 | 3416 | 100 | 2000-05-02 | 2019-11-14 | 6502879 | 24.3 | 1161 | 133 | 0 |
| LSE | etf | deslistado | 1157 | 1157 | 100 | 1989-03-01 | 2016-06-08 | 1163985 | 51.0 | 102 | 19 | 1135 |
| MC | accion | activo | 235 | 235 | 100 | 1990-01-02 | 2016-04-27 | 780568 | 7.4 | 173 | 85 | 0 |
| MC | accion | deslistado | 131 | 131 | 100 | 1991-12-02 | 2014-07-09 | 263316 | 13.3 | 48 | 39 | 128 |
| MC | etf | activo | 6 | 6 | 100 | 2006-12-28 | 2008-01-02 | 22829 | 24.5 | 3 | 0 | 0 |
| MC | etf | deslistado | 45 | 45 | 100 | 2009-07-16 | 2010-07-12 | 24280 | 7.0 | 0 | 0 | 45 |
| PA | etf | activo | 721 | 721 | 100 | 2001-01-29 | 2020-05-28 | 1389567 | 6.5 | 135 | 36 | 0 |
| PA | etf | deslistado | 442 | 439 | 99 | 2000-04-12 | 2014-05-28 | 577527 | 15.4 | 54 | 6 | 425 |
| SW | etc | activo | 1 | 1 | 100 | 2010-12-23 | 2010-12-23 | 3386 | 0.0 | 0 | 0 | 0 |
| SW | etf | activo | 1239 | 1239 | 100 | 2000-09-18 | 2018-03-23 | 2150775 | 21.4 | 366 | 35 | 0 |
| SW | etf | deslistado | 946 | 945 | 100 | 2000-01-04 | 2015-01-02 | 798705 | 48.0 | 201 | 0 | 928 |
| XETRA | etc | activo | 76 | 76 | 100 | 2006-11-06 | 2016-11-14 | 208715 | 16.8 | 0 | 4 | 0 |
| XETRA | etf | activo | 3549 | 3549 | 100 | 2000-04-13 | 2022-04-06 | 5972023 | 7.9 | 1108 | 44 | 0 |
| XETRA | etf | deslistado | 880 | 879 | 100 | 1988-11-16 | 2015-05-20 | 1244045 | 24.5 | 196 | 2 | 868 |

**Lectura (revisada a mano el 2026-12-02)**
- Tipos de cambio y EONIA: los 13 huecos son festivos de 1999-2001. Desde 2002 no falta ningún día hábil TARGET.
- €STR: completo.
- Curvas: 9 de los 10 huecos son 24 o 31 de diciembre (el BCE no calcula curvas esos días). El 14-12-2021 falta
  también en la API del BCE (comprobado): es un hueco de la fuente. Las variables que usen curvas deben tomar el
  último dato disponible en la fecha, sin rellenar hacia delante más de un día hábil sin marcarlo.
- Estadísticas (Eurostat, INE): sin huecos; el PIB empieza en 1995-T2 porque la variación trimestral necesita el
  trimestre anterior.
- Letras (BdE): fechas de emisión irregulares, sin cálculo de huecos. El plazo de 18 meses dejó de emitirse en 2013.
- FRED: el único hueco mensual es **octubre de 2025** en el IPC y el paro de EE. UU. FRED lo devuelve sin valor
  (".", comprobado en el raw): la BLS no publicó ese mes, probablemente por el cierre del gobierno federal de
  octubre-noviembre de 2025. Es un hueco de la fuente; no se rellena. Las series diarias (T-bill, bono a 10 años)
  no tienen huecos medibles hasta tener el calendario de EE. UU.
- EODHD (carga inicial del 2026-12-02, 22 millones de precios de 13.459 instrumentos):
  - Prácticamente todos los instrumentos (activos y deslistados) tienen precios: el sesgo de supervivencia en ETFs
    europeos queda cubierto en los datos. 3.717 deslistados tienen fecha de cierre; los que no la tienen no
    registran ninguna sesión con volumen > 0.
  - **Cuarentena alta en Londres y SIX** (24 % y 21 % en activos; ~50 % en deslistados): muchas líneas de cotización
    de ETFs apenas se negocian. Para el universo (hito 0.8) habrá que elegir la línea líquida de cada ISIN y exigir
    liquidez mínima; nunca usar filas en cuarentena como precio negociable.
  - **Monedas**: `GBX` (peniques) en 1.578 instrumentos de Londres frente a `GBP` en 1.038. Convertir antes de comparar.
  - **Errores del proveedor detectados**: 77 filas sueltas con fecha 1969-12-31 (fecha cero de Unix), retiradas con
    evento de auditoría y filtradas en el adaptador; 100 filas con máximo < mínimo y unas 87.000 (0,4 %) con el
    cierre fuera de [mínimo, máximo]. Estas dos últimas se tratarán en los controles del hito 0.5.
  - **ETFs con precios anteriores a 2000** (14 instrumentos, 14736 filas): en Europa apenas había ETFs; puede
    ser historia reconstruida por el proveedor o productos reclasificados. Revisar en el hito 0.5 antes de usar
    esos tramos.
  - Índices: IBEX 35 desde 1991, EURO STOXX 50 desde 1986, DAX (rentabilidad bruta) desde 1980 y S&P 500 desde
    1927. **EODHD no ofrece índices FTSE** en este plan.
  - Se corrigió un error de ingesta: 3 niveles de índices de una sesión todavía abierta se habían guardado como
    cierre; retirados con evento de auditoría. El adaptador descarta ya las sesiones sin cerrar.
