# Puerta de la Fase 2: octava ejecución, LIMITADA DE LAS 11:00 (preregistro 2.7f) — 2026-12-17

La ejecución real (limitada del día a las 11:00, collar del 3 %) nunca se validó en el backtest. Con solo apertura y cierre diarios, el precio de las 11:00 se aproxima con el peor de los dos para cada operación (E, decide) y con su media (F, se publica). Misma política y tolerancias; criterios y regla de parada en config/preregistro_2_7f.yaml.


Datos `as_of=2026-12-03T13:02:06.416409+00:00`. Pipeline = gemelo del runtime por el circuito de envío real (verificador, títulos al precio límite, ejecución solo si el precio de la variante alcanza el límite). Motor y gemelo con los mismos costes, el mismo precio de ejecución y la liquidez mínima siempre. 100 € iniciales y 250 €/mes. Tiempo total: 126 min. Es la ejecución número ocho sobre el mismo recorrido.

## Resumen

| Variante | Ejecución | Deslizamiento | Comisión mín. | Papel | fidelidad (2010-2026) | control de la regla | coste frente al benchmark | límites nunca violados |
|---|---|---|---|---|---|---|---|---|
| E | sesion | 2 pb | 3.75 € | veredicto | ✔ | ✔ | ✔ | ✘ |
| F | sesion | 2 pb | 3.75 € | se publica | ✔ | ✔ | ✔ | ✘ |

TWR anual y caída máxima del pipeline 2010-2026: E 5.17% / -12.4%; F 5.16% / -12.5%.

## Veredicto (variantes A y B)

- ✘ variante E

Regla del preregistro: si los límites vuelven a fallar solo por las mismas causas que en la quinta ejecución, la puerta queda «aceptada por el titular», no superada. Si A o B fallan por otra causa, decide el titular; no se cambia la política para rescatarla. Los 10 simulacros preregistrados pasan como tests (`tests/unit/test_drills_fase2.py`).

## Variante D: cuánto informa la apertura

| ETF | Sesiones 2010-2026 | Apertura igual al cierre | Sin apertura (se usa el cierre) |
|---|---|---|---|
| 4GLD.XETRA | 4109 | 1.8% | 0.0% |
| 8PSG.XETRA | 1720 | 0.2% | 0.0% |
| EUNL.XETRA | 4084 | 3.6% | 0.0% |
| LYXIB.MC | 4031 | 0.7% | 0.0% |
| SXRP.XETRA | 4096 | 22.7% | 0.0% |
| XEON.XETRA | 4101 | 6.9% | 0.0% |

Donde la apertura es igual al cierre o falta, D ejecuta al cierre. D no decide: la apertura no aproxima la ejecución a las 11:00 (preregistro).

## Variante E: sesion peor, 2 pb, comisión mínima 3.75 € (veredicto)

### 1. Fidelidad

| Ventana | TWR motor | TWR pipeline | Dif. | Caída motor | Caída pipeline | Dif. | Operaciones motor / pipeline | Bloqueos del envío | Recortes al límite |
|---|---|---|---|---|---|---|---|---|---|
| 2010-2026 (4GLD) | 4.98% | 5.17% | +0.20 pp | -12.4% | -12.4% | +0.02 pp | 106 / 104 | 2 | 22 |
| 2020-2026 (8PSG) | 5.18% | 5.39% | +0.21 pp | -7.4% | -7.4% | +0.02 pp | 44 / 42 | 0 | 5 |

### 2. Control de la regla (límite del 17 %, tabla S fija)

| | Efecto en TWR (con − sin) | Efecto en la caída | Cambios de escalón |
|---|---|---|---|
| Motor | -0.28 pp | -0.29 pp | 8 |
| Pipeline | -0.40 pp | -0.44 pp | 13 |

Diferencia de efectos: TWR -0.12 pp (tolerancia 0.25 pp), caída -0.15 pp (tolerancia 2.0 pp).

- Cambios del motor: 2015-10-01 → 1, 2015-11-02 → 0, 2020-04-01 → 2, 2020-05-04 → 0, 2022-10-03 → 1, 2022-12-01 → 0, 2023-01-02 → 1, 2023-02-01 → 0
- Cambios del pipeline: 2010-10-01 → 0, 2011-07-05 → 1, 2011-12-14 → 0, 2015-09-03 → 1, 2015-11-02 → 0, 2020-04-01 → 2, 2020-05-04 → 0, 2022-07-01 → 1, 2022-08-01 → 0, 2022-10-03 → 1, 2023-01-02 → 2, 2023-02-01 → 1, 2023-04-03 → 0
  (pueden diferir: la caída se mide sobre la cartera REAL; declarado en el preregistro).
- Bloqueos del envío en el control: [(datetime.date(2012, 1, 25), 'el verificador rechaza el lote: SXRP.XETRA: sin cierre reciente a 2012-01-24', ['SXRP.XETRA: sin cierre reciente a 2012-01-24']), (datetime.date(2013, 11, 29), 'el verificador rechaza el lote: SXRP.XETRA: sin cierre reciente a 2013-11-28', ['SXRP.XETRA: sin cierre reciente a 2013-11-28']), (datetime.date(2012, 1, 25), 'el verificador rechaza el lote: SXRP.XETRA: sin cierre reciente a 2012-01-24', ['SXRP.XETRA: sin cierre reciente a 2012-01-24']), (datetime.date(2013, 11, 29), 'el verificador rechaza el lote: SXRP.XETRA: sin cierre reciente a 2013-11-28', ['SXRP.XETRA: sin cierre reciente a 2013-11-28'])]

### 3. Coste frente al benchmark (motor, 2010-2026)

- Patrimonio neto tras IRPF: con regla 74.342,31 €. sin regla 74.342,31 € → coste 0,000% (máximo 0,53%),
- Caída: con regla -12.41%, sin regla -12.41% (máximo: sin regla + 0,1 pp).
- Simulador del 1.3: medido en la Fase 1 con el mismo sistema (docs/calidad/2026-12-03_limites_v4.md, «coste ≤ 0,53 %»).

### 4. Límites nunca violados

Peso real comprobado desde 6,667 € de patrimonio (desviación declarada).
Se comprueba cuando terminan las órdenes de cada plan mensual: ejecutadas todas o caducadas a las 5 sesiones (corrección de la medida declarada en `config/preregistro_2_7b.yaml`). Se publica también la medida original (cierre de la sesión siguiente al plan), como exige `config/preregistro_2_7c.yaml`; la condición se evalúa con la primera.

| Caso | Objetivos fuera de límites | Planes con peso real comprobado | Peso real fuera | Peso real fuera (medida original) | Fuera por debajo del umbral (se publica) | Bloqueos del envío |
|---|---|---|---|---|---|---|
| Backtest completo | 0 | 169 | 1 | 1 | 10 | 2 |
| 75 arranques escalonados | 0 | 7049 | 2 | 2 | 672 | 63 |

- Arranque 2011-12-01: [(datetime.date(2014, 5, 5), 7511, [('renta_variable', 0.22)])]
- Arranque 2013-03-01: [(datetime.date(2015, 9, 4), 7999, [('renta_variable', 0.22)])]
- Completo: [(datetime.date(2026, 2, 3), 78121, [('oro', 0.229)])]
- (medida original) Arranque 2011-12-01: [(datetime.date(2014, 5, 5), 7511, [('renta_variable', 0.22)])]
- (medida original) Arranque 2013-03-01: [(datetime.date(2015, 9, 4), 7999, [('renta_variable', 0.22)])]

TWR de los arranques: mediana 3.96%, p10 3.42%, p90 5.05%; peor caída -13.8%.

## Variante F: sesion media, 2 pb, comisión mínima 3.75 € (se publica)

### 1. Fidelidad

| Ventana | TWR motor | TWR pipeline | Dif. | Caída motor | Caída pipeline | Dif. | Operaciones motor / pipeline | Bloqueos del envío | Recortes al límite |
|---|---|---|---|---|---|---|---|---|---|
| 2010-2026 (4GLD) | 5.03% | 5.16% | +0.12 pp | -12.4% | -12.5% | -0.11 pp | 106 / 104 | 1 | 21 |
| 2020-2026 (8PSG) | 5.19% | 5.44% | +0.25 pp | -7.3% | -7.3% | +0.02 pp | 43 / 42 | 0 | 5 |

### 2. Control de la regla (límite del 17 %, tabla S fija)

| | Efecto en TWR (con − sin) | Efecto en la caída | Cambios de escalón |
|---|---|---|---|
| Motor | -0.33 pp | -0.34 pp | 8 |
| Pipeline | -0.34 pp | -0.16 pp | 11 |

Diferencia de efectos: TWR -0.00 pp (tolerancia 0.25 pp), caída +0.18 pp (tolerancia 2.0 pp).

- Cambios del motor: 2015-10-01 → 1, 2015-11-02 → 0, 2020-04-01 → 2, 2020-05-04 → 0, 2022-10-03 → 1, 2022-12-01 → 0, 2023-01-02 → 1, 2023-02-01 → 0
- Cambios del pipeline: 2010-10-01 → 0, 2015-09-03 → 1, 2015-11-02 → 0, 2020-04-01 → 2, 2020-05-04 → 0, 2022-07-01 → 1, 2022-08-01 → 0, 2022-10-03 → 1, 2023-01-02 → 2, 2023-02-01 → 1, 2023-04-03 → 0
  (pueden diferir: la caída se mide sobre la cartera REAL; declarado en el preregistro).
- Bloqueos del envío en el control: [(datetime.date(2012, 1, 25), 'el verificador rechaza el lote: SXRP.XETRA: sin cierre reciente a 2012-01-24', ['SXRP.XETRA: sin cierre reciente a 2012-01-24']), (datetime.date(2012, 1, 25), 'el verificador rechaza el lote: SXRP.XETRA: sin cierre reciente a 2012-01-24', ['SXRP.XETRA: sin cierre reciente a 2012-01-24'])]

### 3. Coste frente al benchmark (motor, 2010-2026)

- Patrimonio neto tras IRPF: con regla 74.567,79 €. sin regla 74.567,79 € → coste 0,000% (máximo 0,53%),
- Caída: con regla -12.41%, sin regla -12.41% (máximo: sin regla + 0,1 pp).
- Simulador del 1.3: medido en la Fase 1 con el mismo sistema (docs/calidad/2026-12-03_limites_v4.md, «coste ≤ 0,53 %»).

### 4. Límites nunca violados

Peso real comprobado desde 6,667 € de patrimonio (desviación declarada).
Se comprueba cuando terminan las órdenes de cada plan mensual: ejecutadas todas o caducadas a las 5 sesiones (corrección de la medida declarada en `config/preregistro_2_7b.yaml`). Se publica también la medida original (cierre de la sesión siguiente al plan), como exige `config/preregistro_2_7c.yaml`; la condición se evalúa con la primera.

| Caso | Objetivos fuera de límites | Planes con peso real comprobado | Peso real fuera | Peso real fuera (medida original) | Fuera por debajo del umbral (se publica) | Bloqueos del envío |
|---|---|---|---|---|---|---|
| Backtest completo | 0 | 169 | 1 | 1 | 10 | 1 |
| 75 arranques escalonados | 0 | 7050 | 1 | 1 | 665 | 63 |

- Arranque 2011-12-01: [(datetime.date(2014, 5, 5), 7527, [('renta_variable', 0.224)])]
- Completo: [(datetime.date(2026, 2, 3), 77747, [('oro', 0.225)])]
- (medida original) Arranque 2011-12-01: [(datetime.date(2014, 5, 5), 7527, [('renta_variable', 0.224)])]

TWR de los arranques: mediana 4.03%, p10 3.50%, p90 5.06%; peor caída -13.7%.
