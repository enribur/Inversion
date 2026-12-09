# Puerta de la Fase 2: sexta ejecución (preregistro 2.7e) — 2026-12-09

Datos `as_of=2026-12-03T13:02:06.416409+00:00`. Pipeline = gemelo del runtime por el circuito de envío real (verificador, títulos al precio límite, ejecución solo si el precio de la variante alcanza el límite). Motor y gemelo con los mismos costes, el mismo precio de ejecución y la liquidez mínima siempre. 100 € iniciales y 250 €/mes. Tiempo total: 282 min. Es la ejecución número seis sobre el mismo recorrido.

## Resumen

| Variante | Ejecución | Deslizamiento | Comisión mín. | Papel | fidelidad (2010-2026) | control de la regla | coste frente al benchmark | límites nunca violados |
|---|---|---|---|---|---|---|---|---|
| A | cierre | 2 pb | 3.75 € | veredicto | ✔ | ✔ | ✔ | ✘ |
| B | cierre | 10 pb | 3.75 € | veredicto | ✔ | ✔ | ✔ | ✘ |
| C | cierre | 20 pb | 3.75 € | se publica | ✔ | ✔ | ✔ | ✘ |
| D | apertura | 2 pb | 3.75 € | se publica | ✔ | ✔ | ✔ | ✘ |
| A3 | cierre | 2 pb | 3.00 € | referencia | ✘ | ✔ | ✔ | ✘ |

TWR anual y caída máxima del pipeline 2010-2026: A 5.15% / -12.5%; B 5.03% / -12.8%; C 5.13% / -12.5%; D 5.19% / -12.4%; A3 5.21% / -12.4%.
Efecto de la comisión (A − A3, 3,75 € frente a 3 €): -0.06 pp de TWR anual.

## Veredicto (variantes A y B)

- ✘ variante A
- ✘ variante B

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

## Variante A: cierre sesion siguiente, 2 pb, comisión mínima 3.75 € (veredicto)

### 1. Fidelidad

| Ventana | TWR motor | TWR pipeline | Dif. | Caída motor | Caída pipeline | Dif. | Operaciones motor / pipeline | Bloqueos del envío | Recortes al límite |
|---|---|---|---|---|---|---|---|---|---|
| 2010-2026 (4GLD) | 4.91% | 5.15% | +0.24 pp | -12.9% | -12.5% | +0.34 pp | 105 / 104 | 1 | 23 |
| 2020-2026 (8PSG) | 5.23% | 5.46% | +0.23 pp | -7.4% | -7.4% | -0.00 pp | 43 / 42 | 0 | 5 |

### 2. Control de la regla (límite del 17 %, tabla S fija)

| | Efecto en TWR (con − sin) | Efecto en la caída | Cambios de escalón |
|---|---|---|---|
| Motor | -0.28 pp | -0.05 pp | 8 |
| Pipeline | -0.39 pp | -0.21 pp | 13 |

Diferencia de efectos: TWR -0.11 pp (tolerancia 0.25 pp), caída -0.15 pp (tolerancia 2.0 pp).

- Cambios del motor: 2015-10-01 → 1, 2015-11-02 → 0, 2020-04-01 → 2, 2020-05-04 → 0, 2022-10-03 → 1, 2022-12-01 → 0, 2023-01-02 → 1, 2023-02-01 → 0
- Cambios del pipeline: 2010-10-01 → 0, 2011-07-05 → 1, 2011-12-14 → 0, 2015-09-03 → 1, 2015-11-02 → 0, 2020-04-01 → 2, 2020-05-04 → 0, 2022-07-01 → 1, 2022-08-01 → 0, 2022-10-03 → 1, 2023-01-02 → 2, 2023-02-01 → 1, 2023-04-03 → 0
  (pueden diferir: la caída se mide sobre la cartera REAL; declarado en el preregistro).
- Bloqueos del envío en el control: [(datetime.date(2012, 1, 25), 'el verificador rechaza el lote: SXRP.XETRA: sin cierre reciente a 2012-01-24', ['SXRP.XETRA: sin cierre reciente a 2012-01-24']), (datetime.date(2012, 1, 25), 'el verificador rechaza el lote: SXRP.XETRA: sin cierre reciente a 2012-01-24', ['SXRP.XETRA: sin cierre reciente a 2012-01-24'])]

### 3. Coste frente al benchmark (motor, 2010-2026)

- Patrimonio neto tras IRPF: con regla 73.793,93 €. sin regla 73.793,93 € → coste 0,000% (máximo 0,53%),
- Caída: con regla -12.86%, sin regla -12.86% (máximo: sin regla + 0,1 pp).
- Simulador del 1.3: medido en la Fase 1 con el mismo sistema (docs/calidad/2026-12-03_limites_v4.md, «coste ≤ 0,53 %»).

### 4. Límites nunca violados

Peso real comprobado desde 6,667 € de patrimonio (desviación declarada).
Se comprueba cuando terminan las órdenes de cada plan mensual: ejecutadas todas o caducadas a las 5 sesiones (corrección de la medida declarada en `config/preregistro_2_7b.yaml`). Se publica también la medida original (cierre de la sesión siguiente al plan), como exige `config/preregistro_2_7c.yaml`; la condición se evalúa con la primera.

| Caso | Objetivos fuera de límites | Planes con peso real comprobado | Peso real fuera | Peso real fuera (medida original) | Fuera por debajo del umbral (se publica) | Bloqueos del envío |
|---|---|---|---|---|---|---|
| Backtest completo | 0 | 169 | 1 | 1 | 10 | 1 |
| 75 arranques escalonados | 0 | 7051 | 2 | 2 | 673 | 63 |

- Arranque 2011-12-01: [(datetime.date(2014, 5, 5), 7523, [('renta_variable', 0.224)])]
- Arranque 2013-03-01: [(datetime.date(2015, 9, 4), 8018, [('renta_variable', 0.224)])]
- Completo: [(datetime.date(2026, 2, 3), 77753, [('oro', 0.225)])]
- (medida original) Arranque 2011-12-01: [(datetime.date(2014, 5, 5), 7523, [('renta_variable', 0.224)])]
- (medida original) Arranque 2013-03-01: [(datetime.date(2015, 9, 4), 8018, [('renta_variable', 0.224)])]

TWR de los arranques: mediana 4.04%, p10 3.58%, p90 5.13%; peor caída -13.8%.

## Variante B: cierre sesion siguiente, 10 pb, comisión mínima 3.75 € (veredicto)

### 1. Fidelidad

| Ventana | TWR motor | TWR pipeline | Dif. | Caída motor | Caída pipeline | Dif. | Operaciones motor / pipeline | Bloqueos del envío | Recortes al límite |
|---|---|---|---|---|---|---|---|---|---|
| 2010-2026 (4GLD) | 4.94% | 5.03% | +0.08 pp | -12.3% | -12.8% | -0.49 pp | 104 / 102 | 2 | 27 |
| 2020-2026 (8PSG) | 5.22% | 5.41% | +0.18 pp | -7.4% | -7.4% | +0.02 pp | 43 / 42 | 0 | 5 |

### 2. Control de la regla (límite del 17 %, tabla S fija)

| | Efecto en TWR (con − sin) | Efecto en la caída | Cambios de escalón |
|---|---|---|---|
| Motor | -0.36 pp | -0.45 pp | 8 |
| Pipeline | -0.24 pp | -0.00 pp | 13 |

Diferencia de efectos: TWR +0.12 pp (tolerancia 0.25 pp), caída +0.45 pp (tolerancia 2.0 pp).

- Cambios del motor: 2015-10-01 → 1, 2015-11-02 → 0, 2020-04-01 → 2, 2020-05-04 → 0, 2022-10-03 → 1, 2022-12-01 → 0, 2023-01-02 → 1, 2023-02-01 → 0
- Cambios del pipeline: 2010-10-01 → 0, 2011-07-05 → 1, 2011-12-14 → 0, 2015-09-03 → 1, 2015-11-02 → 0, 2020-04-01 → 2, 2020-05-04 → 0, 2022-07-01 → 1, 2022-08-01 → 0, 2022-10-03 → 1, 2023-01-02 → 2, 2023-02-01 → 1, 2023-04-03 → 0
  (pueden diferir: la caída se mide sobre la cartera REAL; declarado en el preregistro).
- Bloqueos del envío en el control: [(datetime.date(2012, 1, 25), 'el verificador rechaza el lote: SXRP.XETRA: sin cierre reciente a 2012-01-24', ['SXRP.XETRA: sin cierre reciente a 2012-01-24']), (datetime.date(2013, 11, 29), 'el verificador rechaza el lote: SXRP.XETRA: sin cierre reciente a 2013-11-28', ['SXRP.XETRA: sin cierre reciente a 2013-11-28']), (datetime.date(2012, 1, 25), 'el verificador rechaza el lote: SXRP.XETRA: sin cierre reciente a 2012-01-24', ['SXRP.XETRA: sin cierre reciente a 2012-01-24']), (datetime.date(2013, 11, 29), 'el verificador rechaza el lote: SXRP.XETRA: sin cierre reciente a 2013-11-28', ['SXRP.XETRA: sin cierre reciente a 2013-11-28'])]

### 3. Coste frente al benchmark (motor, 2010-2026)

- Patrimonio neto tras IRPF: con regla 74.352,37 €. sin regla 74.352,37 € → coste 0,000% (máximo 0,53%),
- Caída: con regla -12.26%, sin regla -12.26% (máximo: sin regla + 0,1 pp).
- Simulador del 1.3: medido en la Fase 1 con el mismo sistema (docs/calidad/2026-12-03_limites_v4.md, «coste ≤ 0,53 %»).

### 4. Límites nunca violados

Peso real comprobado desde 6,667 € de patrimonio (desviación declarada).
Se comprueba cuando terminan las órdenes de cada plan mensual: ejecutadas todas o caducadas a las 5 sesiones (corrección de la medida declarada en `config/preregistro_2_7b.yaml`). Se publica también la medida original (cierre de la sesión siguiente al plan), como exige `config/preregistro_2_7c.yaml`; la condición se evalúa con la primera.

| Caso | Objetivos fuera de límites | Planes con peso real comprobado | Peso real fuera | Peso real fuera (medida original) | Fuera por debajo del umbral (se publica) | Bloqueos del envío |
|---|---|---|---|---|---|---|
| Backtest completo | 0 | 169 | 0 | 0 | 10 | 2 |
| 75 arranques escalonados | 0 | 7049 | 2 | 2 | 670 | 65 |

- Arranque 2011-12-01: [(datetime.date(2014, 5, 5), 7513, [('renta_variable', 0.22)])]
- Arranque 2013-03-01: [(datetime.date(2015, 9, 4), 8011, [('renta_variable', 0.224)])]
- (medida original) Arranque 2011-12-01: [(datetime.date(2014, 5, 5), 7513, [('renta_variable', 0.22)])]
- (medida original) Arranque 2013-03-01: [(datetime.date(2015, 9, 4), 8011, [('renta_variable', 0.224)])]

TWR de los arranques: mediana 4.01%, p10 3.52%, p90 5.05%; peor caída -13.4%.

## Variante C: cierre sesion siguiente, 20 pb, comisión mínima 3.75 € (se publica)

### 1. Fidelidad

| Ventana | TWR motor | TWR pipeline | Dif. | Caída motor | Caída pipeline | Dif. | Operaciones motor / pipeline | Bloqueos del envío | Recortes al límite |
|---|---|---|---|---|---|---|---|---|---|
| 2010-2026 (4GLD) | 4.97% | 5.13% | +0.16 pp | -12.5% | -12.5% | +0.00 pp | 101 / 104 | 1 | 22 |
| 2020-2026 (8PSG) | 5.16% | 5.40% | +0.24 pp | -7.4% | -7.4% | -0.01 pp | 43 / 42 | 0 | 8 |

### 2. Control de la regla (límite del 17 %, tabla S fija)

| | Efecto en TWR (con − sin) | Efecto en la caída | Cambios de escalón |
|---|---|---|---|
| Motor | -0.35 pp | -0.30 pp | 8 |
| Pipeline | -0.39 pp | -0.17 pp | 13 |

Diferencia de efectos: TWR -0.04 pp (tolerancia 0.25 pp), caída +0.13 pp (tolerancia 2.0 pp).

- Cambios del motor: 2015-10-01 → 1, 2015-11-02 → 0, 2020-04-01 → 2, 2020-05-04 → 0, 2022-10-03 → 1, 2022-12-01 → 0, 2023-01-02 → 1, 2023-02-01 → 0
- Cambios del pipeline: 2010-10-01 → 0, 2011-07-05 → 1, 2011-12-14 → 0, 2015-09-03 → 1, 2015-11-02 → 0, 2020-04-01 → 2, 2020-05-04 → 0, 2022-07-01 → 1, 2022-08-01 → 0, 2022-10-03 → 1, 2023-01-02 → 2, 2023-02-01 → 1, 2023-04-03 → 0
  (pueden diferir: la caída se mide sobre la cartera REAL; declarado en el preregistro).
- Bloqueos del envío en el control: [(datetime.date(2012, 1, 25), 'el verificador rechaza el lote: SXRP.XETRA: sin cierre reciente a 2012-01-24', ['SXRP.XETRA: sin cierre reciente a 2012-01-24']), (datetime.date(2012, 1, 25), 'el verificador rechaza el lote: SXRP.XETRA: sin cierre reciente a 2012-01-24', ['SXRP.XETRA: sin cierre reciente a 2012-01-24'])]

### 3. Coste frente al benchmark (motor, 2010-2026)

- Patrimonio neto tras IRPF: con regla 74.337,75 €. sin regla 74.337,75 € → coste 0,000% (máximo 0,53%),
- Caída: con regla -12.54%, sin regla -12.54% (máximo: sin regla + 0,1 pp).
- Simulador del 1.3: medido en la Fase 1 con el mismo sistema (docs/calidad/2026-12-03_limites_v4.md, «coste ≤ 0,53 %»).

### 4. Límites nunca violados

Peso real comprobado desde 6,667 € de patrimonio (desviación declarada).
Se comprueba cuando terminan las órdenes de cada plan mensual: ejecutadas todas o caducadas a las 5 sesiones (corrección de la medida declarada en `config/preregistro_2_7b.yaml`). Se publica también la medida original (cierre de la sesión siguiente al plan), como exige `config/preregistro_2_7c.yaml`; la condición se evalúa con la primera.

| Caso | Objetivos fuera de límites | Planes con peso real comprobado | Peso real fuera | Peso real fuera (medida original) | Fuera por debajo del umbral (se publica) | Bloqueos del envío |
|---|---|---|---|---|---|---|
| Backtest completo | 0 | 169 | 0 | 0 | 10 | 1 |
| 75 arranques escalonados | 0 | 7048 | 2 | 2 | 672 | 62 |

- Arranque 2011-12-01: [(datetime.date(2014, 5, 5), 7503, [('renta_variable', 0.221)])]
- Arranque 2013-03-01: [(datetime.date(2015, 9, 4), 7999, [('renta_variable', 0.22)])]
- (medida original) Arranque 2011-12-01: [(datetime.date(2014, 5, 5), 7503, [('renta_variable', 0.221)])]
- (medida original) Arranque 2013-03-01: [(datetime.date(2015, 9, 4), 7999, [('renta_variable', 0.22)])]

TWR de los arranques: mediana 3.94%, p10 3.43%, p90 4.98%; peor caída -13.4%.

## Variante D: apertura sesion siguiente, 2 pb, comisión mínima 3.75 € (se publica)

### 1. Fidelidad

| Ventana | TWR motor | TWR pipeline | Dif. | Caída motor | Caída pipeline | Dif. | Operaciones motor / pipeline | Bloqueos del envío | Recortes al límite |
|---|---|---|---|---|---|---|---|---|---|
| 2010-2026 (4GLD) | 5.11% | 5.19% | +0.09 pp | -12.7% | -12.4% | +0.22 pp | 105 / 104 | 1 | 23 |
| 2020-2026 (8PSG) | 5.27% | 5.49% | +0.22 pp | -7.3% | -7.2% | +0.02 pp | 44 / 42 | 0 | 7 |

### 2. Control de la regla (límite del 17 %, tabla S fija)

| | Efecto en TWR (con − sin) | Efecto en la caída | Cambios de escalón |
|---|---|---|---|
| Motor | -0.36 pp | -0.04 pp | 8 |
| Pipeline | -0.40 pp | -0.29 pp | 11 |

Diferencia de efectos: TWR -0.04 pp (tolerancia 0.25 pp), caída -0.24 pp (tolerancia 2.0 pp).

- Cambios del motor: 2015-10-01 → 1, 2015-11-02 → 0, 2020-04-01 → 2, 2020-05-04 → 0, 2022-10-03 → 1, 2022-12-01 → 0, 2023-01-02 → 1, 2023-02-01 → 0
- Cambios del pipeline: 2010-10-01 → 0, 2015-09-03 → 1, 2015-11-02 → 0, 2020-04-01 → 2, 2020-05-04 → 0, 2022-07-01 → 1, 2022-08-01 → 0, 2022-10-03 → 1, 2023-01-02 → 2, 2023-02-01 → 1, 2023-04-03 → 0
  (pueden diferir: la caída se mide sobre la cartera REAL; declarado en el preregistro).
- Bloqueos del envío en el control: [(datetime.date(2012, 1, 25), 'el verificador rechaza el lote: SXRP.XETRA: sin cierre reciente a 2012-01-24', ['SXRP.XETRA: sin cierre reciente a 2012-01-24']), (datetime.date(2012, 1, 25), 'el verificador rechaza el lote: SXRP.XETRA: sin cierre reciente a 2012-01-24', ['SXRP.XETRA: sin cierre reciente a 2012-01-24'])]

### 3. Coste frente al benchmark (motor, 2010-2026)

- Patrimonio neto tras IRPF: con regla 74.804,80 €. sin regla 74.804,80 € → coste 0,000% (máximo 0,53%),
- Caída: con regla -12.65%, sin regla -12.65% (máximo: sin regla + 0,1 pp).
- Simulador del 1.3: medido en la Fase 1 con el mismo sistema (docs/calidad/2026-12-03_limites_v4.md, «coste ≤ 0,53 %»).

### 4. Límites nunca violados

Peso real comprobado desde 6,667 € de patrimonio (desviación declarada).
Se comprueba cuando terminan las órdenes de cada plan mensual: ejecutadas todas o caducadas a las 5 sesiones (corrección de la medida declarada en `config/preregistro_2_7b.yaml`). Se publica también la medida original (cierre de la sesión siguiente al plan), como exige `config/preregistro_2_7c.yaml`; la condición se evalúa con la primera.

| Caso | Objetivos fuera de límites | Planes con peso real comprobado | Peso real fuera | Peso real fuera (medida original) | Fuera por debajo del umbral (se publica) | Bloqueos del envío |
|---|---|---|---|---|---|---|
| Backtest completo | 0 | 169 | 1 | 1 | 10 | 1 |
| 75 arranques escalonados | 0 | 7050 | 0 | 0 | 669 | 63 |

- Completo: [(datetime.date(2026, 2, 3), 78014, [('oro', 0.228)])]

TWR de los arranques: mediana 4.01%, p10 3.49%, p90 5.05%; peor caída -13.7%.

## Variante A3: cierre sesion siguiente, 2 pb, comisión mínima 3.00 € (referencia)

### 1. Fidelidad

| Ventana | TWR motor | TWR pipeline | Dif. | Caída motor | Caída pipeline | Dif. | Operaciones motor / pipeline | Bloqueos del envío | Recortes al límite |
|---|---|---|---|---|---|---|---|---|---|
| 2010-2026 (4GLD) | 4.91% | 5.21% | +0.30 pp | -12.7% | -12.4% | +0.25 pp | 103 / 104 | 1 | 22 |
| 2020-2026 (8PSG) | 5.40% | 5.49% | +0.09 pp | -7.3% | -7.3% | +0.02 pp | 43 / 42 | 0 | 8 |

### 2. Control de la regla (límite del 17 %, tabla S fija)

| | Efecto en TWR (con − sin) | Efecto en la caída | Cambios de escalón |
|---|---|---|---|
| Motor | -0.12 pp | +0.26 pp | 8 |
| Pipeline | -0.36 pp | -0.28 pp | 11 |

Diferencia de efectos: TWR -0.23 pp (tolerancia 0.25 pp), caída -0.54 pp (tolerancia 2.0 pp).

- Cambios del motor: 2015-10-01 → 1, 2015-11-02 → 0, 2020-04-01 → 2, 2020-05-04 → 0, 2022-10-03 → 1, 2022-12-01 → 0, 2023-01-02 → 1, 2023-02-01 → 0
- Cambios del pipeline: 2010-10-01 → 0, 2015-09-03 → 1, 2015-11-02 → 0, 2020-04-01 → 2, 2020-05-04 → 0, 2022-07-01 → 1, 2022-08-01 → 0, 2022-10-03 → 1, 2023-01-02 → 2, 2023-02-01 → 1, 2023-04-03 → 0
  (pueden diferir: la caída se mide sobre la cartera REAL; declarado en el preregistro).
- Bloqueos del envío en el control: [(datetime.date(2012, 1, 25), 'el verificador rechaza el lote: SXRP.XETRA: sin cierre reciente a 2012-01-24', ['SXRP.XETRA: sin cierre reciente a 2012-01-24']), (datetime.date(2012, 1, 25), 'el verificador rechaza el lote: SXRP.XETRA: sin cierre reciente a 2012-01-24', ['SXRP.XETRA: sin cierre reciente a 2012-01-24'])]

### 3. Coste frente al benchmark (motor, 2010-2026)

- Patrimonio neto tras IRPF: con regla 73.025,57 €. sin regla 73.025,57 € → coste 0,000% (máximo 0,53%),
- Caída: con regla -12.67%, sin regla -12.67% (máximo: sin regla + 0,1 pp).
- Simulador del 1.3: medido en la Fase 1 con el mismo sistema (docs/calidad/2026-12-03_limites_v4.md, «coste ≤ 0,53 %»).

### 4. Límites nunca violados

Peso real comprobado desde 6,667 € de patrimonio (desviación declarada).
Se comprueba cuando terminan las órdenes de cada plan mensual: ejecutadas todas o caducadas a las 5 sesiones (corrección de la medida declarada en `config/preregistro_2_7b.yaml`). Se publica también la medida original (cierre de la sesión siguiente al plan), como exige `config/preregistro_2_7c.yaml`; la condición se evalúa con la primera.

| Caso | Objetivos fuera de límites | Planes con peso real comprobado | Peso real fuera | Peso real fuera (medida original) | Fuera por debajo del umbral (se publica) | Bloqueos del envío |
|---|---|---|---|---|---|---|
| Backtest completo | 0 | 169 | 0 | 0 | 10 | 1 |
| 75 arranques escalonados | 0 | 7054 | 1 | 1 | 669 | 64 |

- Arranque 2011-12-01: [(datetime.date(2014, 5, 5), 7540, [('renta_variable', 0.223)])]
- (medida original) Arranque 2011-12-01: [(datetime.date(2014, 5, 5), 7540, [('renta_variable', 0.223)])]

TWR de los arranques: mediana 4.13%, p10 3.64%, p90 5.16%; peor caída -13.4%.

## Diagnóstico de las violaciones de A y B (añadido tras la ejecución)

Ninguna es de ejecución ni nueva en su mecanismo. Diagnóstico del pipeline de A y de B en el arranque
2011-12-01 repitiendo la ejecución sin registrar nada (el resto ya estaba diagnosticado en la quinta):

- **Completo, 2026-02-03, oro 22,5 % (A; también D):** el mismo día y la misma causa que en la quinta (23,1 %
  entonces): el oro sube entre dos revisiones mensuales. B y C no la tienen.
- **Arranque 2013-03-01, 2015-09-04, renta variable 22,4 % (A, B, C):** la misma de la quinta (patrimonio ≈ 8.000 €,
  déficit pequeño que no llega a la orden mínima de 500 €).
- **Arranque 2011-12-01, 2014-05-05, renta variable 22,4 % (A), 22,0 % (B), 22,1 % (C), 22,3 % (A3); en la quinta
  no salía:** patrimonio ≈ 7.500 €. El plan de mayo decide con el cierre del 30-04, cuando la RV estaba en el
  23,2 % (A) o en el 22,8 % (B), dentro de mínimo − banda (22,5 %), y no ordena nada. El 2-05 la aportación de
  250 € (+3,4 % de patrimonio en caja) y el mercado bajan la RV por debajo de la banda. Para corregirla había
  ≈ 360-380 € de caja, menos que la orden mínima de 500 €, y la política no vende el monetario (20,4 %, dentro de
  banda) para comprar. Es la misma causa ya aceptada: el peso se mueve entre revisiones y, con poco patrimonio, la
  orden mínima impide corregir déficits pequeños. Aparece ahora porque la comisión de 3,75 € y la liquidez mínima
  cambian algunos títulos y fechas de compra en ese arranque, y con ellos la caja de ese mes.

Exceso máximo sobre la banda: 0,5 pp (B, RV). **Según el criterio del preregistro 2.7e, los límites fallan solo por
las mismas causas que en la quinta ejecución: la puerta queda «aceptada por el titular», no superada.**

**Crítica (se declara):**
- La fidelidad de A pasa por 0,01 pp (+0,24 pp con 0,25 pp de tolerancia). La referencia A3 (3 €) da +0,30 pp y la
  superaría. En la quinta ejecución, con la misma comisión pero sin la liquidez mínima siempre, dio +0,04 pp. La
  diferencia viene del gemelo frente al motor (los títulos al precio límite y la espera de la venta que paga una
  compra), no de un sesgo de la comisión. El pipeline sale **siempre** por encima del motor (+0,08 a +0,30 pp en las
  cinco variantes). Que A pase depende de un margen menor que la variación entre variantes: no se considera robusto.
  El paper (2.6) es la medida real.
- Es la sexta ejecución sobre el mismo recorrido; no hubo selección (no aplica el Deflated Sharpe), pero cada
  corrección se decidió tras ver la anterior.
