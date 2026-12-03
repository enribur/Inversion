# Puerta de la Fase 2: backtest — 2026-12-03

Datos `as_of=2026-12-03T13:02:06.416409+00:00`. Pipeline = gemelo del runtime por el circuito de envío real (verificador, títulos al precio límite, ejecución solo si el cierre alcanza el límite). 100 € iniciales y 250 €/mes. Tiempo: 58 min.

## 1. Fidelidad

| Ventana | TWR motor | TWR pipeline | Dif. | Caída motor | Caída pipeline | Dif. | Operaciones motor / pipeline | Bloqueos del envío | Recortes al límite |
|---|---|---|---|---|---|---|---|---|---|
| 2010-2026 (4GLD) | 5.06% | 5.17% | +0.11 pp | -13.1% | -13.1% | +0.07 pp | 135 / 132 | 4 | 9 |
| 2020-2026 (8PSG) | 5.41% | 5.41% | -0.01 pp | -9.0% | -9.0% | -0.00 pp | 47 / 45 | 0 | 2 |

## 2. Control de la regla (límite del 17 %, tabla S fija)

| | Efecto en TWR (con − sin) | Efecto en la caída | Cambios de escalón |
|---|---|---|---|
| Motor | -0.35 pp | +0.32 pp | 8 |
| Pipeline | -0.42 pp | +0.45 pp | 11 |

Diferencia de efectos: TWR -0.07 pp (tolerancia 0.25 pp), caída +0.13 pp (tolerancia 2.0 pp).

- Cambios del motor: 2015-10-01 → 1, 2015-11-02 → 0, 2020-04-01 → 2, 2020-05-04 → 0, 2022-10-03 → 1, 2022-12-01 → 0, 2023-01-02 → 1, 2023-02-01 → 0
- Cambios del pipeline: 2010-10-01 → 0, 2015-09-03 → 1, 2015-11-02 → 0, 2020-04-01 → 2, 2020-05-04 → 0, 2022-07-01 → 1, 2022-08-01 → 0, 2022-10-03 → 1, 2023-01-02 → 2, 2023-02-01 → 1, 2023-04-03 → 0
  (pueden diferir: la caída se mide sobre la cartera REAL; declarado en el preregistro).
- Bloqueos del envío en el control: [(datetime.date(2012, 1, 25), 'el verificador rechaza el lote: SXRP.XETRA: sin cierre reciente a 2012-01-24', ['SXRP.XETRA: sin cierre reciente a 2012-01-24']), (datetime.date(2012, 6, 8), 'el verificador rechaza el lote: SXRP.XETRA: sin cierre reciente a 2012-06-07', ['SXRP.XETRA: sin cierre reciente a 2012-06-07']), (datetime.date(2013, 11, 29), 'el verificador rechaza el lote: SXRP.XETRA: sin cierre reciente a 2013-11-28', ['SXRP.XETRA: sin cierre reciente a 2013-11-28']), (datetime.date(2014, 1, 30), 'el verificador rechaza el lote: SXRP.XETRA: sin cierre reciente a 2014-01-29', ['SXRP.XETRA: sin cierre reciente a 2014-01-29']), (datetime.date(2012, 1, 25), 'el verificador rechaza el lote: SXRP.XETRA: sin cierre reciente a 2012-01-24', ['SXRP.XETRA: sin cierre reciente a 2012-01-24'])]

## 3. Coste frente al benchmark (motor, 2010-2026)

- Patrimonio neto tras IRPF: con regla 73.436,26 €. sin regla 73.436,26 € → coste 0,000% (máximo 0,53%),
- Caída: con regla -13.14%, sin regla -13.14% (máximo: sin regla + 0,1 pp).
- Simulador del 1.3: medido en la Fase 1 con el mismo sistema (docs/calidad/2026-12-03_limites_v4.md, «coste ≤ 0,53 %»).

## 4. Límites nunca violados

Peso real comprobado desde 6,667 € de patrimonio (desviación declarada).

| Caso | Objetivos fuera de límites | Planes con peso real comprobado | Peso real fuera | Fuera por debajo del umbral (se publica) | Bloqueos del envío |
|---|---|---|---|---|---|
| Backtest completo | 0 | 169 | 0 | 11 | 4 |
| 75 arranques escalonados | 0 | 7055 | 22 | 732 | 188 |

- Arranque 2012-07-01: [(datetime.date(2017, 5, 3), 16468, [('España', 0.231)]), (datetime.date(2017, 6, 2), 16721, [('España', 0.233)])]
- Arranque 2012-10-01: [(datetime.date(2015, 9, 4), 9455, [('renta_variable', 0.223)])]
- Arranque 2012-12-01: [(datetime.date(2015, 2, 3), 7131, [('España', 0.238)]), (datetime.date(2015, 3, 3), 7498, [('España', 0.234)])]
- Arranque 2013-06-01: [(datetime.date(2015, 7, 2), 6875, [('España', 0.249)]), (datetime.date(2015, 8, 6), 7166, [('España', 0.247)])]
- Arranque 2013-07-01: [(datetime.date(2015, 8, 6), 6820, [('España', 0.271)])]
- Arranque 2013-10-01: [(datetime.date(2015, 11, 3), 6691, [('España', 0.247)]), (datetime.date(2015, 12, 2), 6980, [('España', 0.24)])]
- Arranque 2014-09-01: [(datetime.date(2017, 1, 3), 7406, [('España', 0.226)]), (datetime.date(2017, 2, 6), 7648, [('España', 0.225)])]
- Arranque 2015-10-01: [(datetime.date(2017, 12, 4), 6708, [('España', 0.253)]), (datetime.date(2018, 1, 3), 6968, [('España', 0.249)])]
- Arranque 2016-05-01: [(datetime.date(2018, 11, 2), 7600, [('renta_variable', 0.221)])]

TWR de los arranques: mediana 4.12%, p10 3.58%, p90 5.06%; peor caída -13.5%.

## 5. Simulacros

Los 10 preregistrados, como tests (`tests/unit/test_drills_fase2.py`), pasan en la suite.

## Veredicto del backtest

- ✔ fidelidad (2010-2026)
- ✔ control de la regla
- ✔ coste frente al benchmark
- ✘ límites nunca violados

Quedan para cerrar la puerta: auditorías de registro y preregistros y la revisión independiente del código (2.7).