# Puerta de la Fase 2: backtest — 2026-12-04

Datos `as_of=2026-12-03T13:02:06.416409+00:00`. Pipeline = gemelo del runtime por el circuito de envío real (verificador, títulos al precio límite, ejecución solo si el cierre alcanza el límite). 100 € iniciales y 250 €/mes. Tiempo: 56 min.

## 1. Fidelidad

| Ventana | TWR motor | TWR pipeline | Dif. | Caída motor | Caída pipeline | Dif. | Operaciones motor / pipeline | Bloqueos del envío | Recortes al límite |
|---|---|---|---|---|---|---|---|---|---|
| 2010-2026 (4GLD) | 5.24% | 5.26% | +0.03 pp | -12.4% | -12.9% | -0.55 pp | 105 / 104 | 2 | 9 |
| 2020-2026 (8PSG) | 5.33% | 5.31% | -0.02 pp | -7.3% | -7.3% | +0.05 pp | 43 / 43 | 0 | 0 |

## 2. Control de la regla (límite del 17 %, tabla S fija)

| | Efecto en TWR (con − sin) | Efecto en la caída | Cambios de escalón |
|---|---|---|---|
| Motor | -0.27 pp | -0.46 pp | 8 |
| Pipeline | -0.27 pp | +0.09 pp | 11 |

Diferencia de efectos: TWR -0.01 pp (tolerancia 0.25 pp), caída +0.55 pp (tolerancia 2.0 pp).

- Cambios del motor: 2015-10-01 → 1, 2015-11-02 → 0, 2020-04-01 → 2, 2020-05-04 → 0, 2022-10-03 → 1, 2022-12-01 → 0, 2023-01-02 → 1, 2023-02-01 → 0
- Cambios del pipeline: 2010-10-01 → 0, 2015-09-03 → 1, 2015-11-02 → 0, 2020-04-01 → 2, 2020-05-04 → 0, 2022-07-01 → 1, 2022-08-01 → 0, 2022-10-03 → 1, 2023-01-02 → 2, 2023-02-01 → 1, 2023-04-03 → 0
  (pueden diferir: la caída se mide sobre la cartera REAL; declarado en el preregistro).
- Bloqueos del envío en el control: [(datetime.date(2012, 1, 25), 'el verificador rechaza el lote: SXRP.XETRA: sin cierre reciente a 2012-01-24', ['SXRP.XETRA: sin cierre reciente a 2012-01-24']), (datetime.date(2013, 8, 9), 'el verificador rechaza el lote: SXRP.XETRA: sin cierre reciente a 2013-08-08', ['SXRP.XETRA: sin cierre reciente a 2013-08-08']), (datetime.date(2012, 1, 25), 'el verificador rechaza el lote: SXRP.XETRA: sin cierre reciente a 2012-01-24', ['SXRP.XETRA: sin cierre reciente a 2012-01-24']), (datetime.date(2013, 8, 9), 'el verificador rechaza el lote: SXRP.XETRA: sin cierre reciente a 2013-08-08', ['SXRP.XETRA: sin cierre reciente a 2013-08-08'])]

## 3. Coste frente al benchmark (motor, 2010-2026)

- Patrimonio neto tras IRPF: con regla 74.633,24 €. sin regla 74.633,24 € → coste 0,000% (máximo 0,53%),
- Caída: con regla -12.35%, sin regla -12.35% (máximo: sin regla + 0,1 pp).
- Simulador del 1.3: medido en la Fase 1 con el mismo sistema (docs/calidad/2026-12-03_limites_v4.md, «coste ≤ 0,53 %»).

## 4. Límites nunca violados

Peso real comprobado desde 6,667 € de patrimonio (desviación declarada).
Se comprueba cuando terminan las órdenes de cada plan mensual: ejecutadas todas o caducadas a las 5 sesiones (corrección de la medida declarada en `config/preregistro_2_7b.yaml`). Se publica también la medida original (cierre de la sesión siguiente al plan), como exige `config/preregistro_2_7c.yaml`; la condición se evalúa con la primera.

| Caso | Objetivos fuera de límites | Planes con peso real comprobado | Peso real fuera | Peso real fuera (medida original) | Fuera por debajo del umbral (se publica) | Bloqueos del envío |
|---|---|---|---|---|---|---|
| Backtest completo | 0 | 170 | 1 | 1 | 10 | 2 |
| 75 arranques escalonados | 0 | 7054 | 2 | 3 | 704 | 96 |

- Arranque 2016-07-01: [(datetime.date(2019, 1, 3), 7551, [('renta_variable', 0.221)])]
- Arranque 2016-12-01: [(datetime.date(2020, 4, 2), 10259, [('renta_variable', 0.222)])]
- Completo: [(datetime.date(2026, 3, 9), 77981, [('oro', 0.227)])]
- (medida original) Arranque 2013-11-01: [(datetime.date(2016, 1, 5), 6801, [('renta_variable', 0.221)])]
- (medida original) Arranque 2016-07-01: [(datetime.date(2019, 1, 3), 7551, [('renta_variable', 0.221)])]
- (medida original) Arranque 2016-12-01: [(datetime.date(2020, 4, 2), 10259, [('renta_variable', 0.222)])]

TWR de los arranques: mediana 4.05%, p10 3.57%, p90 5.14%; peor caída -13.6%.

## 5. Simulacros

Los 10 preregistrados, como tests (`tests/unit/test_drills_fase2.py`), pasan en la suite.

## Veredicto del backtest

- ✔ fidelidad (2010-2026)
- ✔ control de la regla
- ✔ coste frente al benchmark
- ✘ límites nunca violados

Quedan para cerrar la puerta: auditorías de registro y preregistros y la revisión independiente del código (2.7).