# Plan del hito 0.4: series largas y empalmes índice → instrumento

Estado: **aprobado el 2026-12-02** con las opciones recomendadas (A, B, C y D: la primera de cada una).

## 0. Objetivo y cierre

Los ETFs UCITS candidatos tienen 10-20 años de historia; validar la asignación entre clases de activo exige
periodos que no contienen (inflación de los setenta, 1929, tipos al alza). Este hito:

1. carga series largas (Kenneth French, AQR, Macrohistory JST, Shiller y oro) con su regla de `known_at`;
2. añade los índices de rentabilidad total diarios de EODHD que sirven de puente;
3. define y prueba la regla de empalme índice → instrumento por clase de activo, con su informe.

**Criterio de cierre** ("informe de empalmes"):
1. Cada serie larga cargada, con raw inmutable, idempotente y reproceso, y su regla de `known_at` documentada
   (`docs/fuentes/<fuente>.md`) y testeada (`tests/lookahead/`).
2. Una regla de empalme (`splice_rule`) por clase de activo del §2 de `plan_fase0.md`, con su justificación.
3. Informe de empalmes: continuidad en la fecha de empalme, diferencia de seguimiento observada en el solape
   frente a la supuesta, y rentabilidad / volatilidad / máxima caída de cada clase **con y sin** el tramo empalmado.
4. Las series empalmadas se marcan `quality_flag = empalmado` y nunca se mezclan con precios negociables.
5. CI en verde sin internet; tests en vivo aparte.

Fuera de este hito: acciones españolas, ITF y cripto (0.4b); controles de calidad completos (0.5).

## 1. Fuentes

| Fuente | Qué se usa | Frecuencia e inicio | Acceso | Regla de `known_at` propuesta |
|---|---|---|---|---|
| Kenneth French Data Library | Mercado de EE. UU. (Mkt-RF + RF), mercados desarrollados, Europa y emergentes; factores (para fases posteriores) | Mensual: EE. UU. desde 1926-07; internacional desde 1990-07; emergentes desde 1989-07 | Gratis, ZIP con CSV | Sin vintages. Histórico: fin del mes + 2 meses (la biblioteca se actualiza con retraso), `pit_aproximado`. Cada descarga guarda el fichero: las revisiones futuras quedan como versiones nuevas |
| AQR Data Library | *Time Series Momentum* (seguimiento de tendencia); *Century of Factor Premia* | Mensual: TSMOM desde 1985; Century desde 1926 (algunas desde 1800) | Gratis, Excel; condiciones de uso a revisar en 0.4a | Igual que French: fin del mes + 2 meses, `pit_aproximado` |
| Macrohistory JST (R6) | Rentabilidad total de acciones, bonos y letras; IPC; para España y 17 países | Anual, 1870-2020 | Gratis, licencia CC BY-NC-SA (uso personal permitido; a confirmar en 0.4a) | `known_at` = fecha de publicación de la versión R6 (conservador: nada de esa base se conocía antes). Solo para asignación estratégica y escenarios, **no** para validar señales |
| Shiller (`ie_data.xls`) | S&P Composite: precio, dividendo, beneficio, IPC, bono a 10 años; CAPE | Mensual desde 1871 | Gratis, Excel | Precio y bono: fin de mes + 1 día hábil. Dividendos y beneficios de los últimos meses son **estimaciones** de Shiller (`naturaleza = estimacion`); los de años cerrados, `pit_aproximado` con retraso de 6 meses |
| Oro | XAU/USD diario | Desde 1979-12 (EODHD `XAUUSD.FOREX`); XAU/EUR desde 1998 | Ya contratado | Cierre de Londres + 3 h, igual que los precios |
| Índices de EODHD (nuevos) | S&P 500 TR (1988), EURO STOXX 50 neto (1986), STOXX Europe 600 neto (1991), IBEX TR (2011) | Diaria | Ya contratado | Igual que los índices actuales |

**Tipo de cambio antes de 1999** (para pasar a EUR series en USD): el BCE empieza en 1999. Propongo el marco alemán de
FRED (`DEXGEUS`, diario desde 1971) convertido al tipo fijo de 1,95583 DEM/EUR, marcado `pit_aproximado`. Antes de
1971, series en USD sin convertir: el análisis en EUR empieza en 1971.

## 2. Empalmes por clase de activo

| Clase | Tramo 1 (más antiguo) | Tramo 2 | Tramo 3 | Instrumento |
|---|---|---|---|---|
| Renta variable global | French: EE. UU. 1926-1990 (mensual) | French: desarrollados 1990-hoy (mensual, USD → EUR) | — | ETF UCITS de acumulación desde su lanzamiento |
| Renta variable España | JST España (anual, solo escenarios) | IBEX 35 precio + dividendos de JST hasta 2011 (**estimación**) | IBEX TR (EODHD) 2011-hoy | ETF sobre el IBEX |
| Bonos de gobierno euro | Rendimientos del Bund (Bundesbank / FRED) → rentabilidad aproximada por duración | Curvas del BCE 2004-hoy → índice sintético 1-3 y 3-7 años | — | ETF de bonos soberanos euro |
| Bonos ligados a la inflación | **Sin empalme**: historia corta e índices de pago. Solo historia del instrumento | — | — | ETF de inflación euro |
| Oro | XAU/USD 1979-hoy, en EUR desde 1971/1999 según §1 | — | — | ETC de oro físico |
| Liquidez remunerada | €STR / EONIA (ya cargados), letras del Tesoro (BdE) | — | — | ETF monetario |
| Seguimiento de tendencia | AQR TSMOM 1985-hoy (bruto) **menos** comisión y costes de un producto real | — | — | Fondo UCITS de futuros gestionados, si lo hay |

**Regla de empalme** (de `plan_fase0.md` §4): antes del lanzamiento del instrumento se usa la serie de referencia
menos un lastre anual (`annual_drag`) = TER del instrumento + diferencia de seguimiento. Propuesta: lastre **fijo y
declarado** por clase (TER real + un margen conservador), no estimado con el solape completo, porque estimarlo con
datos posteriores a la fecha de uso sería *lookahead*. En el informe se compara con la diferencia de seguimiento
observada en el solape, solo como control.

## 3. Riesgos y sesgos (lo digo antes de empezar)

1. **Los empalmes son supuestos**: todos los resultados del backtest se darán con y sin el tramo empalmado.
2. **French y AQR revisan su historia** sin publicar vintages: el `known_at` histórico es aproximado y una revisión
   futura cambiaría resultados pasados. Se guarda cada descarga para poder medirlo.
3. **Series académicas sin costes**: AQR TSMOM es una cartera de investigación con apalancamiento y sin comisiones; un
   fondo real rinde bastante menos. Sin descontar costes, el seguimiento de tendencia saldría sobrevalorado.
4. **Sesgo de EE. UU.** en 1926-1990 (el mercado que mejor salió del siglo XX). Contraste con JST (17 países).
5. **Bonos reconstruidos desde rendimientos**: aproximación por duración. Error pequeño en mensual, mayor en cupones
   altos (años ochenta). Se mide frente a un índice real en el solape, si se dispone de uno.
6. **IBEX con dividendos antes de 2011** es una estimación (dividendo anual de JST repartido por meses): se marca
   `estimacion` y no se usa para señales de corto plazo.
7. **Frecuencia mezclada**: anual (JST), mensual (French, AQR, Shiller) y diaria. Ningún motor usa frecuencias mayores
   que la de la serie: las anuales no sirven para validar reglas mensuales.
8. **Oro antes de 1971**: precio fijo de Bretton Woods, no un mercado. Empieza en 1971 (USD) para el análisis.

## 4. Decisiones que necesito de ti

- **A. Oro**: EODHD (`XAUUSD`, ya pagado, desde 1979) **(recomendado)** o registrarse en el World Gold Council
  (desde 1968, con condiciones de uso más restrictivas).
- **B. Renta variable global**: French (gratis, mensual, en USD) **(recomendado)** o comprar datos MSCI (diarios en
  EUR, de pago y con licencia restrictiva).
- **C. Lastre del empalme**: fijo y declarado por clase **(recomendado)** o estimado en ventana móvil con datos
  anteriores a cada fecha (más complejo; solo tiene sentido con solapes largos).
- **D. Bonos**: aceptar la reconstrucción desde rendimientos como estimación marcada **(recomendado)**.

## 5. Esquema (migración 0005)

- `long_history_series`: añadir `currency`, `return_type` (`precio`, `bruto`, `neto`, `exceso`) y `naturaleza`.
- `splice_rule`: añadir `series_order` (tramos encadenados) y `splice_date`.
- Índices nuevos de EODHD y oro: solo configuración (`config/series.yaml`); el oro va a `index_level_daily` como
  `XAUUSD` con tipo `precio`.

## 6. Orden de trabajo

| Paso | Contenido |
|---|---|
| 0.4a | Revisar condiciones de uso y formatos reales de cada fuente; fixtures; fichas `docs/fuentes/*.md` |
| 0.4b' | Migración 0005; índices TR y oro de EODHD (configuración + test en vivo) |
| 0.4c | Adaptadores French y AQR (ZIP / Excel → raw → `long_history_series`), con tests de no-lookahead |
| 0.4d | Adaptadores JST y Shiller (estimaciones marcadas) |
| 0.4e | Tipo de cambio DEM antes de 1999; series en EUR |
| 0.4f | Motor de empalmes (`src/inversion/splice/`): construcción PIT, marca `empalmado`, tests sintéticos (continuidad, lastre, no-lookahead) |
| 0.4g | Informe de empalmes (`docs/calidad/<fecha>_empalmes.md`) con y sin tramos empalmados; Dagster mensual para French/AQR/Shiller |

Estimación: 2-3 semanas de trabajo en sesiones.

## 7. Progreso (2026-12-02)

| Paso | Estado | Notas |
|---|---|---|
| 0.4a | Hecho | Formatos y retrasos reales comprobados. Hallazgos: AQR publica con ≈ 6 meses de retraso y rehace la historia; el precio de Shiller es media mensual; JST R6 es un fichero Stata (aunque el enlace se llame .xlsx); la serie diaria del marco (DEXGEUS) ya no existe |
| 0.4b' | Hecho | Migración 0005; S&P 500 TR, EURO STOXX 50 neto, STOXX 600 neto, IBEX TR y oro. Nueva bolsa `FX` (el test de no-lookahead detectó que el cierre de Nueva York adelantaba la barra del oro) |
| 0.4c-d | Hecho | French (4 ficheros), AQR, Shiller (estimaciones y notas al pie), JST: ≈ 36.000 observaciones |
| 0.4e | Hecho | Marco alemán mensual (EXGEUS); USD → EUR desde 1971 |
| 0.4f | Hecho | `src/inversion/splice/`: tramos, conversión a EUR, lastre fijo, huecos del instrumento marcados, lector PIT (test de no-lookahead) |
| 0.4g | Hecho | `docs/calidad/2026-12-02_empalmes.md`, con lectura crítica |

**Desviaciones del plan**: (1) España antes de 2011 usa un dividendo fijo del 3 % en vez de JST (JST se conoce en
2024: usarlo en una simulación anterior sería lookahead). (2) Los empalmes se definen en `config/empalmes.yaml`
(versionado en git); `splice_rule` se rellenará al elegir instrumentos en el hito 0.8. (3) Bonos: Bund alemán
(Bundesbank, 1972-2004) en lugar de una curva de la zona euro, que no existe antes de 2004.

| 0.4h | Hecho | Bundesbank: curva cupón cero del Bund (2 y 5 años, fin de mes) desde 1972-09: los bonos cubren la inflación de los setenta |

**Hito 0.4 cerrado** (2026-12-02): criterios 1-5 cumplidos. Informe: `docs/calidad/2026-12-02_empalmes.md`.
