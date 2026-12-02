# Cobertura de los datos de los bloques discrecionales (hito 0.4b, 2026-12-02)

Bloques del titular (`docs/diseno.md` §19): valores españoles y criptomonedas (ETPs con respaldo físico). El
sistema controla riesgo, costes y fiscalidad; no recomienda valores en ellos hasta validar sus motores.

## Valores españoles (EODHD, bolsa de Madrid)

| Estado | Acciones | Con precios | Primer precio (mediana) | Filas | % cuarentena | Con dividendos | Con splits | Con cierre |
|---|---:|---:|---|---:|---:|---:|---:|---:|
| Activas | 235 | 235 | 2016-04 | 780.568 | 7,4 | 173 | 85 | — |
| **Deslistadas** | 131 | 131 | 2014-07 | 263.316 | 13,3 | 48 | 39 | 128 |

Detalle en `docs/calidad/2026-12-02_cobertura.md`. Los deslistados (Popular, Abengoa, Bankia, Abertis…) entran:
el universo español puede filtrarse en cada fecha sin sesgo de supervivencia **dentro de lo que cubre EODHD**.
Límites:
- **Inicio del histórico**: mediana en 2014-2016; muchas acciones empiezan después de su salida a bolsa real.
- **Valor final de un deslistado**: EODHD no lo da (Popular: 0 €, no 0,317 €). El backtester necesita una regla de
  deslistado (hito 0.6).
- **ISIN histórico**: EODHD aplica el ISIN de hoy a toda la historia (Aena, Ferrovial). Corrección manual en
  `config/isin_historico.yaml`.
- **Dividendos de ETFs españoles**: faltan antes de 2013 (LYXIB, BBVAI).

## Lista del ITF (AEAT)

| Ejercicio | Sociedades | Cruzan por ISIN con Madrid | Sin cruce |
|---|---:|---:|---|
| 2021 | 57 | — | recuperada de la Wayback Machine (añadida después del informe) |
| 2022 | 56 | — | recuperada de la Wayback Machine (añadida después del informe) |
| 2023 | 53 | 50 | Aena (ISIN antiguo), Ferrovial (española hasta 06-2023), EDP Renováveis (Lisboa) |
| 2024 | 52 | 50 | Aena, EDP Renováveis |
| 2025 | 59 | 56 | Aena, EDP Renováveis, Inmocemento |
| 2026 | 61 | 59 | EDP Renováveis, Inmocemento |

Con `config/isin_historico.yaml` cruzan todas las sociedades que cotizan en Madrid y están en los datos.

## Criptomonedas

**Precio de referencia** (`index_level_daily`, EODHD, barra diaria UTC, `known_at` = 23:59 UTC + 3 h):

| Serie | Desde | Hasta | Días |
|---|---|---|---:|
| `BTC_USD` | 2010-07-13 | 2026-12-01 | 5.986 |
| `ETH_USD` | 2015-08-07 | 2026-12-01 | 4.135 |

Antes de 2014 el precio del bitcoin procede de mercados muy poco líquidos y poco fiables (Mt. Gox): no usar ese
tramo para estimar riesgo sin marcarlo. Se pasa a EUR con el tipo del BCE.

**ETPs negociados en Europa** (cotizaciones con bitcoin, ethereum o cripto en el nombre; filtro aproximado):

| Bolsa | Activas | Deslistadas | Primer precio |
|---|---:|---:|---|
| Xetra | 49 | 15 | 2016-06 |
| SIX | 36 | 14 | 2016-12 |
| Londres | 21 | 0 | 2021-11 |
| París | 15 | 7 | 2021-06 |
| Ámsterdam | 9 | 2 | 2021-06 |

Hay ETPs deslistados, así que el universo de cripto tampoco sufre sesgo de supervivencia en lo que cubre EODHD.
**Pendiente (hito 0.8)**: el respaldo físico, el emisor y la comisión de cada ETP no están en EODHD; hay que tomarlos
del folleto o del KID y registrarlos a mano, verificados, antes de admitir un ETP en el bloque.
