# Puerta de la Fase 2: backtest — 2026-12-04

Datos `as_of=2026-12-03T13:02:06.416409+00:00`. Pipeline = gemelo del runtime por el circuito de envío real (verificador, títulos al precio límite, ejecución solo si el cierre alcanza el límite). 100 € iniciales y 250 €/mes. Tiempo: 56 min.

## 1. Fidelidad

| Ventana | TWR motor | TWR pipeline | Dif. | Caída motor | Caída pipeline | Dif. | Operaciones motor / pipeline | Bloqueos del envío | Recortes al límite |
|---|---|---|---|---|---|---|---|---|---|
| 2010-2026 (4GLD) | 5.24% | 5.27% | +0.04 pp | -12.4% | -12.4% | -0.07 pp | 105 / 104 | 1 | 21 |
| 2020-2026 (8PSG) | 5.33% | 5.50% | +0.17 pp | -7.3% | -7.3% | +0.02 pp | 43 / 42 | 0 | 8 |

## 2. Control de la regla (límite del 17 %, tabla S fija)

| | Efecto en TWR (con − sin) | Efecto en la caída | Cambios de escalón |
|---|---|---|---|
| Motor | -0.27 pp | -0.46 pp | 8 |
| Pipeline | -0.36 pp | -0.35 pp | 11 |

Diferencia de efectos: TWR -0.09 pp (tolerancia 0.25 pp), caída +0.11 pp (tolerancia 2.0 pp).

- Cambios del motor: 2015-10-01 → 1, 2015-11-02 → 0, 2020-04-01 → 2, 2020-05-04 → 0, 2022-10-03 → 1, 2022-12-01 → 0, 2023-01-02 → 1, 2023-02-01 → 0
- Cambios del pipeline: 2010-10-01 → 0, 2015-09-03 → 1, 2015-11-02 → 0, 2020-04-01 → 2, 2020-05-04 → 0, 2022-07-01 → 1, 2022-08-01 → 0, 2022-10-03 → 1, 2023-01-02 → 2, 2023-02-01 → 1, 2023-04-03 → 0
  (pueden diferir: la caída se mide sobre la cartera REAL; declarado en el preregistro).
- Bloqueos del envío en el control: [(datetime.date(2012, 1, 25), 'el verificador rechaza el lote: SXRP.XETRA: sin cierre reciente a 2012-01-24', ['SXRP.XETRA: sin cierre reciente a 2012-01-24']), (datetime.date(2012, 1, 25), 'el verificador rechaza el lote: SXRP.XETRA: sin cierre reciente a 2012-01-24', ['SXRP.XETRA: sin cierre reciente a 2012-01-24'])]

## 3. Coste frente al benchmark (motor, 2010-2026)

- Patrimonio neto tras IRPF: con regla 74.633,24 €. sin regla 74.633,24 € → coste 0,000% (máximo 0,53%),
- Caída: con regla -12.35%, sin regla -12.35% (máximo: sin regla + 0,1 pp).
- Simulador del 1.3: medido en la Fase 1 con el mismo sistema (docs/calidad/2026-12-03_limites_v4.md, «coste ≤ 0,53 %»).

## 4. Límites nunca violados

Peso real comprobado desde 6,667 € de patrimonio (desviación declarada).
Se comprueba cuando terminan las órdenes de cada plan mensual: ejecutadas todas o caducadas a las 5 sesiones (corrección de la medida declarada en `config/preregistro_2_7b.yaml`). Se publica también la medida original (cierre de la sesión siguiente al plan), como exige `config/preregistro_2_7c.yaml`; la condición se evalúa con la primera.

| Caso | Objetivos fuera de límites | Planes con peso real comprobado | Peso real fuera | Peso real fuera (medida original) | Fuera por debajo del umbral (se publica) | Bloqueos del envío |
|---|---|---|---|---|---|---|
| Backtest completo | 0 | 169 | 1 | 1 | 10 | 1 |
| 75 arranques escalonados | 0 | 7054 | 1 | 1 | 709 | 104 |

- Arranque 2013-03-01: [(datetime.date(2015, 9, 4), 8048, [('renta_variable', 0.223)])]
- Completo: [(datetime.date(2026, 2, 3), 78141, [('oro', 0.231)])]
- (medida original) Arranque 2013-03-01: [(datetime.date(2015, 9, 4), 8048, [('renta_variable', 0.223)])]

TWR de los arranques: mediana 4.14%, p10 3.56%, p90 5.18%; peor caída -13.4%.

## 5. Simulacros

Los 10 preregistrados, como tests (`tests/unit/test_drills_fase2.py`), pasan en la suite.

## Veredicto del backtest

- ✔ fidelidad (2010-2026)
- ✔ control de la regla
- ✔ coste frente al benchmark
- ✘ límites nunca violados

Quedan para cerrar la puerta: auditorías de registro y preregistros y la revisión independiente del código (2.7).
## Diagnóstico de las 2 violaciones (añadido tras la ejecución)

Ninguna es de ejecución: todas las órdenes de esos planes se ejecutaron.

- **Completo, 2026-02-03, oro 23,1 %:** al decidir (cierre del 2026-02-02) el oro estaba en el 21,9 %, dentro de
  máximo + banda (22,5 %): la política validada no vende. Al día siguiente el oro sube y queda fuera. Entre dos
  revisiones mensuales el peso se mueve con el mercado (ya declarado en el 2.7c: +7,6 % un día en 2010-2026).
- **Arranque 2013-03-01, 2015-09-04, renta variable 22,3 %:** patrimonio ≈ 8.000 €; la RV en el 22,2-22,8 % (mínimo
  − banda = 22,5 %), un déficit de ≈ 25 € que no llega a la orden mínima de 500 € y sin caja para comprar (3,3 %).
  Granularidad de la orden mínima con poco patrimonio.

Exceso máximo sobre la banda: 0,6 pp (oro) y 0,2 pp (RV), en 2 de 7.223 comprobaciones. Según la regla de parada
del preregistro 2.7d («si falla por otra causa, se informa y decide el titular»), decide el titular; no se hace
ninguna sexta ejecución con cambios de política sin un preregistro aprobado por él.

## Decisión del titular (2026-12-04)

«Aceptar con salvedad». Decidida **después de ver el resultado** y así se declara: los límites se cumplen en cada
revisión mensual de la política validada; entre revisiones el peso puede moverse con el mercado (exceso visto
≤ 0,6 pp sobre máximo + banda) y, con poco patrimonio, la orden mínima puede impedir corregir déficits pequeños. Sin
cambios de política. **Backtest de la puerta de la Fase 2: aprobado con salvedad.** Fase 3: alerta en el panel si
una clase sale de su banda entre revisiones (solo aviso; no opera). La Fase 2 se cierra cuando la cuenta paper de
IBKR supere su semana de órdenes de prueba conciliadas (hito 2.5).
