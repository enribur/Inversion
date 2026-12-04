# Puerta de la Fase 2: backtest — 2026-12-04

Datos `as_of=2026-12-03T13:02:06.416409+00:00`. Pipeline = gemelo del runtime por el circuito de envío real (verificador, títulos al precio límite, ejecución solo si el cierre alcanza el límite). 100 € iniciales y 250 €/mes. Tiempo: 59 min.

## 1. Fidelidad

| Ventana | TWR motor | TWR pipeline | Dif. | Caída motor | Caída pipeline | Dif. | Operaciones motor / pipeline | Bloqueos del envío | Recortes al límite |
|---|---|---|---|---|---|---|---|---|---|
| 2010-2026 (4GLD) | 5.22% | 5.21% | -0.02 pp | -12.8% | -12.9% | -0.09 pp | 125 / 126 | 2 | 8 |
| 2020-2026 (8PSG) | 5.40% | 5.21% | -0.19 pp | -7.7% | -8.5% | -0.86 pp | 46 / 47 | 0 | 3 |

## 2. Control de la regla (límite del 17 %, tabla S fija)

| | Efecto en TWR (con − sin) | Efecto en la caída | Cambios de escalón |
|---|---|---|---|
| Motor | -0.44 pp | -0.40 pp | 8 |
| Pipeline | -0.42 pp | -0.23 pp | 12 |

Diferencia de efectos: TWR +0.02 pp (tolerancia 0.25 pp), caída +0.18 pp (tolerancia 2.0 pp).

- Cambios del motor: 2015-10-01 → 1, 2015-11-02 → 0, 2020-04-01 → 2, 2020-05-04 → 0, 2022-10-03 → 1, 2022-12-01 → 0, 2023-01-02 → 1, 2023-02-01 → 0
- Cambios del pipeline: 2010-10-01 → 0, 2015-09-03 → 1, 2015-11-02 → 0, 2020-04-01 → 2, 2020-05-04 → 1, 2020-06-01 → 0, 2022-07-01 → 1, 2022-08-01 → 0, 2022-10-03 → 1, 2023-01-02 → 2, 2023-02-01 → 1, 2023-04-03 → 0
  (pueden diferir: la caída se mide sobre la cartera REAL; declarado en el preregistro).
- Bloqueos del envío en el control: [(datetime.date(2012, 1, 25), 'el verificador rechaza el lote: SXRP.XETRA: sin cierre reciente a 2012-01-24', ['SXRP.XETRA: sin cierre reciente a 2012-01-24']), (datetime.date(2012, 6, 8), 'el verificador rechaza el lote: SXRP.XETRA: sin cierre reciente a 2012-06-07', ['SXRP.XETRA: sin cierre reciente a 2012-06-07']), (datetime.date(2012, 1, 25), 'el verificador rechaza el lote: SXRP.XETRA: sin cierre reciente a 2012-01-24', ['SXRP.XETRA: sin cierre reciente a 2012-01-24']), (datetime.date(2012, 6, 8), 'el verificador rechaza el lote: SXRP.XETRA: sin cierre reciente a 2012-06-07', ['SXRP.XETRA: sin cierre reciente a 2012-06-07'])]

## 3. Coste frente al benchmark (motor, 2010-2026)

- Patrimonio neto tras IRPF: con regla 74.189,44 €. sin regla 74.189,44 € → coste 0,000% (máximo 0,53%),
- Caída: con regla -12.81%, sin regla -12.81% (máximo: sin regla + 0,1 pp).
- Simulador del 1.3: medido en la Fase 1 con el mismo sistema (docs/calidad/2026-12-03_limites_v4.md, «coste ≤ 0,53 %»).

## 4. Límites nunca violados

Peso real comprobado desde 6,667 € de patrimonio (desviación declarada).
Se comprueba cuando terminan las órdenes de cada plan mensual: ejecutadas todas o caducadas a las 5 sesiones (corrección de la medida declarada en `config/preregistro_2_7b.yaml`).

| Caso | Objetivos fuera de límites | Planes con peso real comprobado | Peso real fuera | Fuera por debajo del umbral (se publica) | Bloqueos del envío |
|---|---|---|---|---|---|
| Backtest completo | 0 | 169 | 0 | 10 | 2 |
| 75 arranques escalonados | 0 | 7057 | 1 | 689 | 116 |

- Arranque 2015-10-01: [(datetime.date(2017, 12, 8), 6727, [('renta_variable', 0.222)])]

TWR de los arranques: mediana 4.12%, p10 3.64%, p90 5.03%; peor caída -13.4%.

## 5. Simulacros

Los 10 preregistrados, como tests (`tests/unit/test_drills_fase2.py`), pasan en la suite.

## Veredicto del backtest

- ✔ fidelidad (2010-2026)
- ✔ control de la regla
- ✔ coste frente al benchmark
- ✘ límites nunca violados

Quedan para cerrar la puerta: auditorías de registro y preregistros y la revisión independiente del código (2.7).